#include "png.h"
#include "digest.h"

#include <windows.h>
#include <wincodec.h>
#include <wrl/client.h>

#include <algorithm>
#include <stdexcept>
#include <sstream>
#include <cstring>
#include <fstream>

namespace pyrrha::bake
{
namespace
{
using Microsoft::WRL::ComPtr;

void success(HRESULT result, const char* step)
{
    if(FAILED(result))
    {
        std::ostringstream error;
        error << step << " failed (0x" << std::hex << static_cast<unsigned>(result) << ")";
        throw std::runtime_error(error.str());
    }
}

struct Apartment
{
    HRESULT result = CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    Apartment()
    {
        if(result!=RPC_E_CHANGED_MODE) success(result,"Initialize COM");
    }
    ~Apartment() { if(SUCCEEDED(result)) CoUninitialize(); }
};

void formatCheck(const GUID& format, unsigned bits)
{
    if(format!=(bits==8 ? GUID_WICPixelFormat24bppBGR : GUID_WICPixelFormat48bppRGB))
        throw std::runtime_error("PNG codec changed pixel format");
}


// The Windows PNG writer may add sRGB and gamma metadata to numeric data.
// Copy only the three critical chunk types used by opaque RGB. Preserve IDAT
// payloads and CRCs byte for byte, then independently decode the final file.
void copyDataPng(const fs::path& encoded, const fs::path& path)
{
    std::ifstream src(encoded,std::ios::binary);
    src.exceptions(std::ios::failbit|std::ios::badbit);
    std::ofstream dst(path,std::ios::binary);
    dst.exceptions(std::ios::failbit|std::ios::badbit);
    char magic[8];
    src.read(magic,8);
    if(std::memcmp(magic,"\x89PNG\r\n\x1a\n",8)) throw std::runtime_error("Invalid encoded PNG");
    dst.write(magic,8);
    std::vector<char> buffer(65536);
    bool header=false, image=false;
    for(;;)
    {
        char prefix[8];
        src.read(prefix,8);
        const std::string type(prefix+4,4);
        std::uint64_t count=0;
        for(int k=0; k<4; ++k) count=count*256+static_cast<unsigned char>(prefix[k]);
        if(count>(1ull<<31)-1) throw std::runtime_error("Invalid PNG chunk size");
        if(type=="IHDR" && !header && count==13) header=true;
        else if(type=="IDAT" && header) image=true;
        else if(type=="IEND" && image && !count) {}
        else if((prefix[4]&32) && type!="tRNS")
        {
            src.seekg(count+4,std::ios::cur);
            continue;
        }
        else throw std::runtime_error("Unexpected encoded PNG chunk");
        dst.write(prefix,8);
        count+=4;
        while(count)
        {
            auto bytes=std::min<std::uint64_t>(count,buffer.size());
            src.read(buffer.data(),bytes);
            dst.write(buffer.data(),bytes);
            count-=bytes;
        }
        if(type=="IEND") break;
    }
    dst.close();
    src.close();
    fs::remove(encoded);
}

void swapRedBlue(std::vector<unsigned char>& bytes)
{
    for(std::size_t j=0; j<bytes.size(); j+=3) std::swap(bytes[j],bytes[j+2]);
}
}

namespace
{
std::string pixelDigest(IWICImagingFactory* factory,const fs::path& path,
                        unsigned width,unsigned height,unsigned bits,const Checkpoint& check)
{
    if(!width || !height || width>8192 || height>8192 || (bits!=8 && bits!=16))
        throw std::invalid_argument("Invalid RGB dimensions or depth");
    const auto stride=width*(3*bits/8);
    ComPtr<IWICBitmapDecoder> decoder;
    success(factory->CreateDecoderFromFilename(path.c_str(),nullptr,GENERIC_READ,
            WICDecodeMetadataCacheOnDemand,&decoder),"Read PNG");
    ComPtr<IWICBitmapFrameDecode> image;
    UINT frames=0;
    GUID container;
    success(decoder->GetContainerFormat(&container),"Read PNG container");
    success(decoder->GetFrameCount(&frames),"Read PNG frame count");
    if(frames!=1 || container!=GUID_ContainerFormatPng) throw std::runtime_error("Expected a single PNG frame");
    success(decoder->GetFrame(0,&image),"Read PNG frame");
    UINT w=0,h=0;
    success(image->GetSize(&w,&h),"Read PNG dimensions");
    if(w!=width || h!=height) throw std::runtime_error("PNG dimensions changed");
    GUID format;
    success(image->GetPixelFormat(&format),"Read PNG format");
    formatCheck(format,bits);
    Digest actual;
    std::vector<unsigned char> block;
    for(unsigned y=0; y<height; y+=32)
    {
        if(check) check();
        unsigned lines=std::min(height-y,32u);
        WICRect rect{0,int(y),int(w),int(lines)};
        block.resize(stride*lines);
        success(image->CopyPixels(&rect,stride,stride*lines,block.data()),"Decode PNG");
        if(bits==8) swapRedBlue(block);
        actual.update(block.data(),block.size());
    }
    return actual.finish();
}
}

std::string decodedPngHash(const fs::path& path,unsigned width,unsigned height,
                           unsigned bits,const Checkpoint& check)
{
    Apartment apartment;
    ComPtr<IWICImagingFactory> factory;
    success(CoCreateInstance(CLSID_WICImagingFactory,nullptr,CLSCTX_INPROC_SERVER,
                             IID_PPV_ARGS(&factory)),"Create imaging factory");
    return pixelDigest(factory.Get(),path,width,height,bits,check);
}

struct Png::Codec
{
    Apartment apartment;
    ComPtr<IWICImagingFactory> factory;
    ComPtr<IWICStream> stream;
    ComPtr<IWICBitmapEncoder> encoder;
    ComPtr<IWICBitmapFrameEncode> frame;
    fs::path path,encoded;
    unsigned width, height, bits, stride, rows=0;
    Digest expected;

    Codec(const fs::path& file, unsigned w, unsigned h, unsigned depth)
        : path(file), width(w), height(h), bits(depth), stride(w*(3*depth/8))
    {
        if(!w || !h || w>8192 || h>8192 || (bits!=8 && bits!=16))
            throw std::invalid_argument("Invalid RGB dimensions or depth");
        encoded=path;
        encoded+=L".codec";
        if(fs::exists(path) || fs::exists(encoded)) throw std::runtime_error("PNG already exists");
        success(CoCreateInstance(CLSID_WICImagingFactory,nullptr,CLSCTX_INPROC_SERVER,
                                 IID_PPV_ARGS(&factory)),"Create imaging factory");
        success(factory->CreateStream(&stream),"Create image stream");
        success(stream->InitializeFromFilename(encoded.c_str(),GENERIC_WRITE),"Create PNG");
        success(factory->CreateEncoder(GUID_ContainerFormatPng,nullptr,&encoder),"Create PNG encoder");
        success(encoder->Initialize(stream.Get(),WICBitmapEncoderNoCache),"Open PNG stream");
        success(encoder->CreateNewFrame(&frame,nullptr),"Create PNG frame");
        success(frame->Initialize(nullptr),"Initialize PNG frame");
        success(frame->SetSize(width,height),"Set PNG size");
        GUID format=bits==8 ? GUID_WICPixelFormat24bppBGR : GUID_WICPixelFormat48bppRGB;
        success(frame->SetPixelFormat(&format),"Set PNG format");
        formatCheck(format,bits);
    }

    std::string verify(const Checkpoint& check)
    {
        auto digest=pixelDigest(factory.Get(),path,width,height,bits,check);
        if(digest!=expected.finish()) throw std::runtime_error("PNG integer samples changed");
        return digest;
    }
};

Png::Png(const fs::path& path, unsigned width, unsigned height, unsigned bits)
    : impl(std::make_unique<Codec>(path,width,height,bits)) {}
Png::~Png() = default;

void Png::append(const std::vector<unsigned char>& rgb)
{
    auto& c=*impl;
    if(!c.frame || rgb.empty() || rgb.size()%c.stride || rgb.size()/c.stride>c.height-c.rows)
        throw std::invalid_argument("Invalid PNG rows");
    c.expected.update(rgb.data(),rgb.size());
    auto block=rgb;
    if(c.bits==8) swapRedBlue(block);
    auto lines=static_cast<UINT>(block.size()/c.stride);
    success(c.frame->WritePixels(lines,c.stride,lines*c.stride,block.data()),"Encode PNG rows");
    c.rows+=lines;
}

std::string Png::finish(const Checkpoint& check)
{
    auto& c=*impl;
    if(!c.frame || c.rows!=c.height) throw std::runtime_error("Incomplete PNG frame");
    success(c.frame->Commit(),"Finish PNG frame");
    success(c.encoder->Commit(),"Finish PNG file");
    c.frame.Reset();
    c.encoder.Reset();
    c.stream.Reset();
    copyDataPng(c.encoded,c.path);
    return c.verify(check);
}
}
