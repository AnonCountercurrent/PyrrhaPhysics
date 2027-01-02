# PyrrhaPhysics

[English](../../README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Tiếng Việt | [Tất cả ngôn ngữ](README.md)

Khung mô phỏng vật lý mã nguồn mở tăng tốc bằng GPU, phục vụ hoạt ảnh vải có độ chân thực cao và quy trình sản xuất ngoại tuyến.

Quy trình chẩn đoán trong Maya 2022 và 2025 lấy mẫu hoạt ảnh, chạy tiến trình độc lập, kiểm tra kết quả và phát lại bộ nhớ đệm theo đường dẫn tương đối của dự án. Quy trình này áp dụng một độ dịch chuyển đã biết để xác minh kết quả. Cả hai cấu hình biên dịch mặc định đều chạy được khi không có CUDA hay thư viện vật lý.

## Cài đặt từ tệp ZIP trên Windows

Chỉ cần cài gói ZIP chung một lần cho cả Maya 2022 và 2025. Đóng Maya rồi chuyển các bản PyrrhaPhysics cũ ra ngoài đường dẫn tìm kiếm mô-đun. Giải nén `PyrrhaPhysics.mod` và thư mục `PyrrhaPhysics` từ một tệp ZIP duy nhất trực tiếp vào `Documents\maya\modules`. Mở Maya và nạp `PyrrhaMaya` trong trình quản lý trình cắm. Dùng Python 3 trên Maya 2022.

## Kiểm tra và tinh chỉnh cảnh quay

- Trên thẻ **Mô phỏng**, kiểm tra tự tiếp xúc của từng vật va chạm và các khoảng hở ban đầu. [Mô phỏng hai trang phục cùng lúc](../../Docs/Layers.md) với vật liệu riêng cho mỗi trang phục. Đặt ma sát với vật va chạm riêng cho từng trang phục. Dùng **Mặt cắt lối vào và quét mục tiêu…** để kiểm tra lúc đưa ngón tay vào, rút ra và khoảng trống còn lại ở hai bên đầu ngón tay. Khi hệ số ma sát bằng 0, tiếp xúc theo pháp tuyến vẫn được duy trì.
- Trên thẻ **Ràng buộc**, dùng **Kéo và thả…** để kiểm tra tầm với của điểm nắm, trọng số, diện tích nghỉ có trọng số và các khóa cường độ. Dùng **Thả dải vải theo đoạn…** để chia dải vải theo chiều dài ở trạng thái nghỉ. Trong **Kéo và thả…**, công cụ [Khoảng hở thực khi nắm…](../../Docs/ShotReview.md#grip-clearance) so sánh các đỉnh đã vẽ trọng số với vật va chạm đã ghi. Trước khi sửa trọng số, lọc theo khoảng cách và hướng bề mặt để xem trước vùng nắm hẹp hơn. Trên một Goal mới, dùng **Lấy hình dạng từ mô phỏng…** để sao chép tư thế từ kết quả mô phỏng vật lý đang gắn. Có thể chỉnh sửa mục tiêu này để mô phỏng lại. Tùy chọn **Mẫu dải vải dài** trên thẻ **Mô phỏng** bật hội tụ nghiêm ngặt, MAS và dự đoán vận tốc cho cả nhóm mô phỏng. Giữ bản cũ và so sánh hình dạng đầu tự do sau khi thả.
- Trên thẻ **Truyền biến dạng**, [kiểm tra toàn bộ lưới cuối](../../Docs/ShotReview.md) hoặc chỉ kiểm tra các đỉnh hay mặt đã chọn. Công cụ **Tìm nguyên nhân đốm trên khung nhìn…** hiển thị khoảng cách cắt gần và xa của camera hiện tại. Bạn có thể tạo bản xem trước hiệu chỉnh tư thế độc lập hoặc so sánh UVs, vật liệu và các điểm bị khóa. Trước khi xuất tư thế đã hiệu chỉnh, kiểm tra toàn bộ lưới trong khoảng khung bị ảnh hưởng. Trên thẻ **Đầu ra**, dùng **Đọc lại từng điểm của chuỗi gần nhất…** để đọc lại các mẫu.
- Trên thẻ **Bộ nhớ đệm**, [tìm thay đổi đầu tiên ở đầu vào và xem thời gian xử lý tác vụ](../../Docs/Timing.md). Dùng **Đến bước con lặp nhiều nhất** để đến bước con có nhiều lần lặp Newton nhất. Khi khởi tạo thông thường từ trạng thái nghỉ, mỗi bước con cho phép 100 lần lặp. Trên thẻ **Mô phỏng**, chọn **Tối đa 320 lần lặp** để tăng giới hạn và giữ nguyên dung sai. Chế độ **Hội tụ nghiêm ngặt** đã cho phép 320 lần lặp. Nếu thay đổi đầu vào mô phỏng, hãy mô phỏng lại từ đầu. Nếu chỉ thay đổi hiển thị, hãy kiểm tra lại bề mặt hiển thị và cập nhật các đầu ra liên quan.
- Trước khi chỉnh sửa, hãy dùng [công cụ kiểm tra](../../Docs/Inspections.md). **Chẩn đoán lực nắm…** hiển thị sai lệch từng điểm của phiên bản đang gắn. **Xem trước tăng mật độ cục bộ…** so sánh phân bố các đỉnh được thêm. Dùng **Xem trước cặp…** trước khi khâu và **Xem cặp…** với đường khâu đã lưu. **Thứ tự lớp cục bộ…** kiểm tra một vùng theo hướng ra ngoài đã chọn. Bản xem trước giữ nguyên lưới và đường khâu. Việc gửi tác vụ vẫn do bước kiểm tra ban đầu quyết định.

## Biên dịch trên Windows x64

Dùng CMake 3.21 (Maya 2022) / 3.27.3 (Maya 2025) trở lên và bộ công cụ phát triển ứng dụng máy tính bằng C++ của Visual Studio. Chạy các lệnh sau trong PowerShell từ thư mục gốc của kho mã.

### 1. Tiến trình độc lập (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Mô-đun Maya

Dùng Maya 2022 hoặc 2025 cùng các tệp tiêu đề và thư viện liên kết nhập của SDK. Nếu Maya không được cài ở vị trí mặc định, đặt `MAYA_LOCATION_2022` hoặc `MAYA_LOCATION_2025` trong phiên dòng lệnh hiện tại.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Chỉ cần biên dịch tiến trình độc lập một lần. Chạy khối lệnh tương ứng cho từng phiên bản Maya bạn sử dụng. Cài mỗi tệp `.mll` vào thư mục mô-đun riêng của phiên bản đó.

**Maya 2022**

```powershell
cmake --preset maya2022
cmake --build --preset maya2022
cmake --install build/worker --config Release --prefix build/stage/2022
cmake --install build/maya2022 --config Release
ctest --preset maya2022 --output-on-failure
```

**Maya 2025**

```powershell
cmake --preset maya2025
cmake --build --preset maya2025
cmake --install build/worker --config Release --prefix build/stage/2025
cmake --install build/maya2025 --config Release
ctest --preset maya2025 --output-on-failure
```

Sau khi sửa mã Python, chạy `./Tools/Install-MayaScripts.ps1` để cập nhật cả hai mô-đun. Thêm `-MayaVersion 2025` nếu chỉ muốn cập nhật Maya 2025.

Bài kiểm tra cơ bản của Maya dùng `mayapy` để nạp, gỡ rồi nạp lại trình cắm đã chuẩn bị, sau đó đối chiếu phiên bản với chương trình xử lý đã cài. Để thử với dự án Maya có sẵn, truyền `-DPYRRHA_TEST_PROJECT="<project root>"` khi cấu hình `maya2022` hoặc `maya2025`. Thư mục dự án phải chứa `workspace.mel`.

Để thử mô-đun ở chế độ tương tác, hãy thêm `build/stage/2022` hoặc `build/stage/2025` vào `MAYA_MODULE_PATH` cho phiên Maya hiện tại trước khi khởi chạy. Chạy đoạn mã sau trong Python Script Editor của Maya.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Sau khi nạp `PyrrhaMaya` trong phiên Maya tương tác, các công cụ khác có thể mở hoặc đưa cửa sổ Physics Manager ra trước bằng `maya.cmds.pyrrha_physics_tools()` trong Python hoặc `pyrrha_physics_tools;` trong MEL. Lệnh này không nhận đối số.

Bạn cũng có thể dùng `./Tools/Open-Maya2022.ps1 -Project "<project root>"` hoặc `./Tools/Open-Maya2025.ps1 -Project "<project root>"` để mở một phiên Maya riêng với mô-đun đã chuẩn bị và Physics Manager. Thêm `-Scene "scenes/example.mb"` để mở một cảnh đáng tin cậy trong dự án đó. Dùng `-Textured -Camera PortraitCam` để mở góc nhìn đã lưu nếu cảnh có nút biến đổi camera tương ứng. Chọn ngôn ngữ cho phiên này bằng [mã ngôn ngữ của bảng điều khiển](../../Docs/Localization.md), chẳng hạn `-Language zh-TW`. Dùng `-Frame 60` để xem một khung nguyên trong khoảng phát của cảnh. Nếu cảnh có đèn, thêm `-SceneLights` để dùng các đèn đó trong khung nhìn. Với vải tối màu, thử `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35` trong cấu hình màu chuẩn của Maya 2022. Các tùy chọn này chỉ ảnh hưởng đến khung nhìn. Dùng `-Check` để kiểm tra việc nạp mô-đun trong một tiến trình thử nghiệm riêng rồi thoát.

Khi được nạp, trình cắm thêm nút **Pyrrha** vào kệ **Custom** của Maya. Nhấp biểu tượng đỏ để mở hoặc đưa ra trước cùng bảng điều khiển như khi dùng **Pyrrha > Physics Manager**. Kệ đang chọn không thay đổi. Nếu đã xóa kệ Custom, hãy dùng trình đơn.

#### Ngôn ngữ bảng điều khiển

Mở **Pyrrha > Physics Manager**. Danh sách ngôn ngữ ở đầu bảng có [24 lựa chọn](../../Docs/Localization.md), bao gồm tiếng Trung giản thể và phồn thể. Lần đầu mở, bảng dùng ngôn ngữ giao diện của Maya. Nếu ngôn ngữ đó chưa được hỗ trợ, bảng dùng tiếng Anh. Maya ghi nhớ lựa chọn của bạn. Khi bảng được gắn vào vùng hẹp, tên thẻ sẽ được rút gọn hoặc thay bằng danh sách chọn trang. Di con trỏ lên thẻ để xem tên đầy đủ.

Thiết lập này áp dụng cho tám trang của Physics Manager. Các cửa sổ khớp một khung, xem trước chuỗi, bản đồ theo chuỗi và lớp nếp gấp đổi ngôn ngữ ngay lập tức. Lựa chọn của bạn và các kết quả đang chờ xác nhận vẫn được giữ nguyên. Trình đơn Maya, Attribute Editor, các công cụ riêng và thông báo gốc từ tiến trình tính toán có thể dùng ngôn ngữ khác. Tên trong cảnh, lệnh, đường dẫn bộ nhớ đệm và ký hiệu đơn vị không thay đổi.

### 3. Chương trình xử lý mã máy tùy chọn

Xem [bản dựng CUDA dành cho phát triển](../../Docs/CudaDevelopment.md) để tìm hiểu về bộ giải C++20 độc lập, các bài kiểm tra CUDA và quy trình chuẩn bị gói dành riêng cho nhà phát triển.

Chỉ dùng CPU, [công cụ kiểm tra chuyển động](../../Docs/Motion.md) đo quá trình ổn định và chuyển động còn lại ở cuối bộ nhớ đệm đã xuất. Có thể giới hạn phép đo ở các đỉnh đầu ra đã chọn.

### 4. Bản đồ kết cấu theo tư thế

Sau khi gắn kết quả mô phỏng vật lý, chọn **Pyrrha > Bake Pose Maps…**. Bản dựng chương trình xử lý độc lập cài đặt cả [PyrrhaBakeWorker](../../Docs/PoseBaking.md). Công cụ này kiểm tra và bake các tư thế mô phỏng đã chọn để tạo bản đồ pháp tuyến trong không gian tiếp tuyến, mặt nạ rủi ro và số đo độ lệch bề mặt cho lưới thưa tương ứng.

Để chỉnh lưới nhận trực tiếp ở một khung đã chọn, dùng **Khớp một khung…** sau khi kiểm tra. Trong [quy trình khớp tư thế tĩnh](../../Docs/PoseFit.md), công cụ kiểm tra các mục tiêu đã thu, khoảng hở giữa các mặt trên cùng tấm vải và sai số khi khớp. Xem các sai số lớn nhất rồi xác nhận cài blend shape trong Maya. Có thể hoàn tác thao tác này. Với [tiến trình khớp liên tục](../../Docs/FitClip.md), bạn cũng có thể xuất và phát lại một đoạn gồm các khung được khớp độc lập. Chế độ kiểm tra chuyển động tùy chọn giữ nguyên kết quả khớp ở khung nguyên. Giữa các tư thế đã lấy mẫu, công cụ kiểm tra khoảng hở với mục tiêu đã ghi và với các mặt vải không kề nhau. Dùng **Khớp và xem trước chuỗi…** để [khớp một khoảng khung, mở lại clip và kiểm tra trong Maya](../../Docs/FitClip.md#motion-preview-in-the-manager) mà vẫn giữ hoạt ảnh của lưới nhận. Chọn **Bản đồ theo chuỗi…** để [bake và xem trước chuỗi đã khớp](../../Docs/ClipMaps.md#maya-window). Vật liệu được kết nối với bản xem trước độc lập. Có thể hoàn tác trong một bước.

Khi có từ hai bản đồ RGB16 hoàn chỉnh trở lên, dùng **Pyrrha > Normal Atlas…**. [Chọn tư thế trung tính](../../Docs/NormalAtlas.md#maya-window), kiểm tra các lớp rồi xuất chuỗi bản đồ pháp tuyến hòa trộn và bản đồ rủi ro đã kiểm tra. Có thể thao tác với atlas trong một cảnh trống của dự án gốc. Các tệp kết cấu xuất cho Maya được đánh số từ 0001. Tệp kê khai ghép từng khung trong cảnh với số tệp tương ứng. Xem cách [đặt thời gian phát cho nút tệp](../../Docs/NormalAtlas.md#timing-a-maya-file-node).

## Chạy chẩn đoán

Nạp mô-đun cục bộ như hướng dẫn ở trên. Trong dự án có trục Y hướng lên, chọn một lưới tam giác có thể chỉnh sửa và không dùng chung thể hiện (instance), rồi chọn **Pyrrha > Create Cloth**. Hoạt ảnh gốc vẫn nằm trên nút hình dạng đầu vào trung gian. Hình dạng kết quả dùng cùng nút biến đổi. Mở **Pyrrha > Physics Manager** để xem quan hệ giữa các đối tượng trong cảnh, khoảng mô phỏng và danh sách bộ nhớ đệm. Attribute Editor và Physics Manager cùng chỉnh sửa một nút bộ giải.

1. Mở thẻ **Mô phỏng**, đặt khoảng khung nguyên gồm cả khung đầu và cuối rồi kiểm tra cảnh.
2. Chạy chẩn đoán. Maya lấy mẫu theo từng đợt ngắn rồi khôi phục thời gian và vùng chọn ban đầu. Với mỗi khung trôi qua kể từ lúc bắt đầu, tiến trình độc lập cộng 1 cm vào tọa độ Y trong không gian thế giới. Lưới nguồn vẫn giữ nguyên.
3. Trên thẻ **Bộ nhớ đệm**, chọn và gắn phiên bản mong muốn. Có thể chuyển giữa đầu vào và bộ nhớ đệm hoặc hoàn tác thao tác gắn. Kéo thanh thời gian không chạy chương trình xử lý. So sánh đầu vào để lấy mẫu và tính lại mã băm mà không tạo tác vụ mới.

Nếu hai trang phục dùng chung bộ giải, chọn chế độ CUDA trên thẻ **Mô phỏng**, sau đó [kiểm tra khoảng hở ban đầu và chạy mô phỏng chung](../../Docs/Layers.md#maya). Gắn cả hai kết quả trên thẻ **Bộ nhớ đệm** để xem hai phía tại nơi tiếp xúc gần nhất.

Để kiểm tra vải giữa các khung, bật **Ghi vị trí bước con** trước khi mô phỏng CUDA với ít nhất hai bước con mỗi khung. Xem dung lượng đĩa ước tính rồi gắn kết quả mới có nhãn **Phát lại bước con ×N**. Phần [Phát lại và lưu trữ](../../Docs/SubstepPlayback.md) áp dụng cho cả tác vụ riêng và chung. Mặc định tùy chọn ghi này tắt.

Khi [kiểm tra bề mặt hiển thị](../../Docs/ShotReview.md#inspect-the-last-visible-mesh), nhấp **Chia theo bộ nhớ đệm**. Giữ **Vị trí trong khoảng** ở 0% để kiểm tra đúng các thời điểm đã ghi. Quét lại ở 50% và 99% để xem trung điểm và thời điểm ngay trước mẫu kế tiếp. Theo mặc định, vải giữ tư thế trước trong khi các vật có hoạt ảnh vẫn có thể di chuyển.

Khi có nhiều lưới đối chiếu, đặt **Đối tượng đo khoảng hở** thành một lưới, chọn **Khoảng hở nhỏ nhất** hoặc **Bề mặt đối chiếu** rồi nhấp **Tìm đỉnh hoặc khoảng hở nhỏ nhất**. Dùng **Đến mẫu hiện tại và chọn** để định vị mặt tương ứng. Đổi lưới vẫn dùng lại kết quả quét trước đó.

Trên thẻ **Bộ nhớ đệm**, thử **Nội suy tuyến tính giữa bước con** với phiên bản đã gắn có ghi bước con. Công cụ nội suy tuyến tính giữa các vị trí đã ghi mà không chạy lại mô phỏng. Với bản mô phỏng chung, tùy chọn chuyển đồng thời cho cả hai trang phục. Hãy kiểm tra lại tiếp xúc vì đường thẳng có thể cắt qua vật cản. Mỗi lần gắn phiên bản, tùy chọn này sẽ tắt. [Chi tiết phát lại](../../Docs/SubstepPlayback.md#between-recorded-poses)

Dùng **Bộ nhớ đệm → So sánh các bản lưu đệm…** để so sánh hai kết quả của cùng một tấm vải. Mặc định chỉ đọc các khung nguyên. Bật [So sánh bước con đã ghi chung](../../Docs/SubstepPlayback.md#compare-shared-substeps) để so sánh mẫu thực mà cả hai phiên bản đều lưu. Ví dụ, bản ghi có 6 và 8 bước con sẽ trùng thời điểm ở mỗi khung nguyên và nửa khung. Biểu đồ giúp định vị thời điểm đầu tiên vượt ngưỡng và đỉnh có độ lệch lớn nhất mà vẫn giữ nguyên bộ nhớ đệm đang gắn.

Trước hết, so sánh cả trang phục. Chọn các đỉnh nắm hoặc đỡ trên lưới kết quả mô phỏng đang gắn, nhấp **Dùng các đỉnh đã chọn** rồi so sánh lại để xem [các cực đại cục bộ và thời điểm vượt ngưỡng](../../Docs/SubstepPlayback.md#compare-a-vertex-selection). Khi chuyển đến cực đại, tập đỉnh vẫn được giữ nguyên. Nhấp lại **Dùng các đỉnh đã chọn** để thay tập đỉnh hoặc **Trở về cả trang phục** để trở về toàn bộ trang phục.

Cảnh lưu đường dẫn tương đối theo dự án trong `cache/pyrrha/<jobId>/`. Khi chuyển dự án, hãy chuyển nguyên thư mục. Tác vụ riêng ghi tệp `result.json` khi hoàn tất. Với [kết quả mô phỏng chung bằng CUDA](../../Docs/Layers.md), giữ thư mục nhóm và thư mục của cả hai trang phục cùng nhau. Tệp `complete.json` dùng chung xác nhận cả hai kết quả đã được xuất. Các lần chạy bị hủy vẫn tách riêng. `pyrCache.outStatus` báo `cache`, `input` hoặc lý do chuyển về đầu vào. Thay đổi ID hoặc thứ tự tam giác sẽ chặn việc gắn. Xem [thiết lập và khả năng tương thích của tác vụ mô phỏng vật lý](../../Docs/PhysicalJobs.md) để biết thông số mô phỏng theo phiên bản và các bước kiểm tra phát lại. Nếu thiếu tệp hoặc khung không hợp lệ, chế độ phát lại chuyển về hoạt ảnh đầu vào.

**Bản phát triển.** Mã định danh kiểu nút chỉ có giá trị tạm thời. Chỉ dùng cảnh thử nghiệm có thể bỏ đi. Hãy xin cấp mã định danh Maya trước khi phân phối trình cắm hay tài nguyên dùng lâu dài. Chọn đường dẫn dự án mà Maya có thể tự mở. Trên một số cấu hình Windows, Maya 2022 và OS dùng các bảng mã khác nhau.

## Mô phỏng một tấm vải

Chuẩn bị [chương trình xử lý CUDA tùy chọn](../../Docs/CudaDevelopment.md) trong thư mục cài đặt. Sau khi chọn **Tạo vải**, mở bảng điều khiển và kiểm tra xem công cụ dò CUDA có hiển thị thiết bị hay không. Tám trang gồm **Thiết lập**, **Vật liệu**, **Ràng buộc**, **Mô phỏng**, **Bộ nhớ đệm**, **Truyền biến dạng**, **Đầu ra** và **Gỡ lỗi**.

1. Đặt khoảng khung và chuyển đến khung đầu. Chuyển chế độ phát lại về đầu vào. Hình dạng ở khung này xác định bề mặt ban đầu. Vận tốc ban đầu bằng 0. Dùng lưới tam giác sạch, không có mặt suy biến và có thứ tự đỉnh nhất quán.
2. Trên thẻ **Thiết lập**, nhấp **Gắn khung nghỉ**. Thao tác này bỏ qua vùng chọn và giữ các đỉnh đã cố định nếu cấu trúc lưới không đổi. Trên thẻ **Ràng buộc**, chọn một số đỉnh của vải rồi nhấp **Cố định các đỉnh đã chọn** để giữ chúng ở vị trí trong không gian thế giới tại khung nghỉ. Nếu các mục tiêu có hoạt ảnh hoặc ràng buộc khác đã đỡ vải, bạn có thể bỏ qua bước cố định đỉnh.
3. Mỗi trang phục ban đầu có một vật liệu vật lý mới. Trên thẻ **Vật liệu**, bạn có thể gán nút vật liệu có sẵn trong cảnh và xem các trang phục chịu ảnh hưởng trước khi sửa vật liệu trong Attribute Editor. **Tách riêng cho đồ này** sao chép các giá trị và chỉ nối bản sao với trang phục này. Có thể hoàn tác trong một bước. **Lưu dưới tên…** lưu một bản sao chưa gán. Các mẫu chỉ cung cấp giá trị ban đầu, chưa được hiệu chuẩn bằng số đo. Đặt độ dày toàn phần theo mm trên trang phục. Khối lượng trên đơn vị diện tích tính bằng g/m², thông số kéo giãn tính bằng Pa, thông số trượt và độ cứng uốn tính bằng N·m đều thuộc về vật liệu. Bộ giải dùng một nửa tổng độ dày để tính tiếp xúc.

   Để giữ nếp gấp, chọn vật liệu trong danh sách rồi thử đặt **Tốc độ chảy dẻo** ở 6/s, **Độ cong tới hạn** ở 30/m và **Mức đổi góc tối đa** ở 85°. Tạo nếp gấp bằng Goal rồi đặt khóa giảm dần cường độ về 0. Tốc độ bằng 0 giúp vải giữ tính đàn hồi. Khi **Thời gian chảy dẻo** bằng 0, góc tự nhiên có thể thay đổi trong suốt cảnh quay. Nhập thời gian tính bằng s để giữ các góc đó sau lần tạo hình đầu tiên. Tính năng [Tính dẻo khi uốn](../../Docs/PhysicalJobs.md#bending-plasticity) yêu cầu bản dựng CUDA đã vá.
4. Nếu cần, chọn một lưới tam giác có hoạt ảnh riêng rồi dùng **Tạo vật va chạm**. Khoảng cách ban đầu phải lớn hơn tổng hai bán kính tiếp xúc. Ở mỗi bước con, chương trình xử lý kéo bề mặt tiếp xúc có độ mềm về phía mục tiêu. Công cụ kiểm tra độ lệch bám theo và đo khoảng cách tới lưới hiển thị tại các thời điểm lấy mẫu. Các phép đo rời rạc không bảo đảm khoảng hở giữa hai mẫu. Trên thẻ **Thiết lập**, chọn vật va chạm để sửa bán kính tính bằng mm hoặc hệ số ma sát. Giá trị mặc định là 0.35, đặt bằng 0 để bỏ ma sát. Bỏ chọn **Bật đường may** để loại mô hình khỏi lần thu dữ liệu mà không xóa nó. Dùng **Chọn lưới** để chọn lưới đầu vào. Thông thường nên giữ **Tự tiếp xúc** ở trạng thái bật. Nếu lưới của bàn tay có hoạt ảnh có mật độ đỉnh cao và bạn đã kiểm tra đủ khoảng hở giữa các ngón trong suốt cảnh quay, bạn có thể tắt tự tiếp xúc riêng cho vật va chạm đó. Tiếp xúc với vải, tự tiếp xúc của vải và tiếp xúc với các vật khác vẫn hoạt động độc lập. Kiểm tra chuyển động của các ngón tay trong suốt cảnh quay trước và sau khi mô phỏng.
5. Trên thẻ **Mô phỏng**, chọn **Mô phỏng vải · CUDA**, kiểm tra rồi chạy mô phỏng. Gắn kết quả mong muốn trên thẻ **Bộ nhớ đệm**. Khi đổi thông số uốn, độ dày hoặc thông số dùng chung, cần mô phỏng lại để thấy chuyển động mới. Các bản cũ vẫn dùng được mà không cần tính lại. Chuyển khung không cập nhật phiên bản đã lưu.

Trong **Mô phỏng**, dùng **Trọng lực Y** để đặt gia tốc thẳng đứng chung tính bằng m/s² (mặc định -9.81, đặt bằng không để bỏ trọng lực). Chỉ tắt **Tự va chạm** khi có thể chấp nhận việc vải tự xuyên qua chính nó. Tiếp xúc bên ngoài vẫn được bật. Các thiết lập này và thiết lập vật va chạm giữ nguyên trong suốt lần mô phỏng. Mặc định **Bộ tiền điều kiện** dùng phương pháp đường chéo. Với lưới lớn, chọn MAS có thể giảm thời gian mô phỏng nhưng tốn thêm thời gian chuẩn bị và có thể làm thay đổi nếp gấp. Danh sách trên thẻ **Bộ nhớ đệm** hiển thị phương pháp đã ghi cho từng kết quả. Lớp phủ trong **Bộ nhớ đệm** cho biết bán kính và ma sát đã ghi kể cả khi thiết lập hiện tại thay đổi. Các bản cũ vẫn phát lại được. Khi kiểm tra đầu vào, công cụ đánh dấu thiết lập bộ giải cũ đã lỗi thời vì các lần thu dữ liệu mới còn dùng dung sai chặt hơn cho phép giải tuyến tính. Xem [tác vụ mô phỏng vật lý](../../Docs/PhysicalJobs.md).

Mặc định **Mô phỏng → Dự đoán vận tốc** được đặt thành **Tự động · Lưới lớn**. Dự đoán hoạt động khi có ít nhất 32768 đỉnh vải. Với mô phỏng chung, tính tổng số đỉnh của hai trang phục. Không tính đỉnh của vật va chạm. Dùng **Luôn bật** hoặc **Luôn tắt** để thay thiết lập mặc định cho cả nhóm mô phỏng. **Luôn tắt** khôi phục cách tính ban đầu của bộ giải. Dự đoán cần [bản dựng CUDA đã vá](../../Docs/CudaDevelopment.md#velocity-prediction) và có thể giảm số lần lặp với cùng số bước con và dung sai. Các nếp gấp cục bộ có thể dịch chuyển. So sánh các phiên bản trên thẻ **Bộ nhớ đệm** trước khi chọn kết quả.

Một bộ giải quản lý khoảng khung, số bước con và các vật va chạm dùng chung. Chọn trang phục trong cảnh hoặc trong Physics Manager để gửi tác vụ và kiểm tra kết quả cho trang phục đó. Mặc định mỗi trang phục được mô phỏng riêng. Dùng **Mô phỏng cặp…** để mô phỏng chung hai trang phục. Vật liệu vật lý không ảnh hưởng đến shader kết xuất.

## Bắt đầu dưới tác dụng của trọng lực

Sau khi dùng **Gắn khung nghỉ**, chọn **Mô phỏng → Khởi tạo** cho trang phục hiện tại. Chế độ **Chuẩn** giữ cách khởi tạo thông thường không có ứng suất, với các đỉnh cố định, mục tiêu mềm hoặc đường may. Với trang phục tựa trên cơ thể, thử hai lần mô phỏng CUDA độc lập, giữ nguyên hình dạng ban đầu, vật liệu, chuyển động và trọng lực.

1. Bật vật va chạm. Với **Chỉ tiếp xúc**, bỏ cố định tất cả các đỉnh, bỏ mọi mục tiêu mềm rồi tắt đường may. Kết quả này là mốc so sánh có tiếp xúc nhưng không có ứng suất ban đầu.
2. Chọn **Không võng**. Dùng **Kiểm tra điểm tựa ban đầu…** để kiểm tra khoảng hở và chọn các đỉnh có thể làm điểm tựa. Khi bật tự tiếp xúc, dùng **Chọn cặp mặt gần nhất trên cùng tấm vải** để kiểm tra các lớp gần nhau. Tách các cặp có phần dư bằng 0 hoặc âm. Chạy lại mô phỏng. Chương trình xử lý tính ứng suất bên trong một lần trước khi bắt đầu bước đầu tiên. Vị trí ban đầu và khối lượng được giữ nguyên. Các đỉnh tự do vẫn có thể trượt, nhấc lên và rơi xuống khi điểm tựa rời đi.
3. Lần lượt gắn từng phiên bản trên thẻ **Bộ nhớ đệm**. Xem **Xem chỉ số bộ giải** và dùng **Chọn thành phần lưới** ở hàng có giá trị đỉnh. Sau khi thay đổi đầu vào, chạy **Kiểm tra đầu vào** rồi mô phỏng lại để cập nhật trạng thái vật liệu.

Mỗi phần tách rời đều cần có điểm tựa. Tại vị trí cơ thể đỡ vải, khoảng cách ban đầu phải lớn hơn tổng hai bán kính và phần chênh lệch phải nhỏ hơn 0.5 mm. Phép tính chỉ xét phản lực nén theo phương pháp tuyến, không dựa vào ma sát. Chế độ **Không võng** cũng hỗ trợ cố định đỉnh thủ công. Dùng **Chuẩn** để mô phỏng chung hai trang phục. Xem [thiết lập, chẩn đoán và giới hạn](../../Docs/SagFree.md).

Khi mô phỏng mới ở chế độ **Không võng**, các số hạng dương của ứng suất ban đầu phụ thuộc vào bình phương chiều dài cạnh được tích phân ẩn trong quá trình chuyển động. Vẫn có thể phát lại bộ nhớ đệm cũ của **Không võng v1**. Chạy lại mô phỏng để dùng phương pháp tích phân mới.

## Quản lý các đỉnh cố định

Mục **Đỉnh cố định** ở đầu thẻ **Ràng buộc** hiển thị số đỉnh cố định trên vải hiện tại. Nhấp **Chọn các đỉnh cố định** để xem tập đỉnh trong Maya. Điều chỉnh vùng chọn rồi nhấp **Thay bằng đỉnh đã chọn** để thay toàn bộ tập đỉnh. Nhấp **Bỏ cố định** để bỏ cố định tất cả các đỉnh. Cả hai thao tác đều có thể hoàn tác và giữ nguyên khung nghỉ, trọng số bám theo cùng các nút ràng buộc. Nếu cấu trúc lưới thay đổi, bỏ cố định các đỉnh cũ, gắn lại tư thế nghỉ mới rồi chọn lại đỉnh. Mô phỏng lại để thay đổi xuất hiện trong bộ nhớ đệm.

Trong Python của Maya, dùng `cmds.pyrBindRest(cloth=cloth, restOnly=True)` để chỉ gắn khung nghỉ, `cmds.pyrSetFixedVertices(cloth=cloth)` để thay tập đỉnh cố định bằng các đỉnh đang chọn và `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` để bỏ cố định. Để tương thích với phiên bản cũ, lệnh `pyrBindRest` vẫn gắn tư thế nghỉ và cố định các đỉnh đã chọn trong cùng một lần gọi. Tùy chọn `noFixed=True` của lệnh này vẫn bỏ cố định mọi đỉnh trong lúc gắn tư thế.

## Tạo chuyển động cho ràng buộc

Mở thẻ **Ràng buộc** hoặc chọn **Pyrrha > Create Constraint**. Chọn các đỉnh trên vải rồi chọn loại ràng buộc.

- **Pin · Ghim đàn hồi** bắt đầu với cường độ 1, giữ các điểm gần vị trí trong không gian thế giới lúc tạo. Các đỉnh đã cố định trên thẻ **Ràng buộc** được ưu tiên.
- Cường độ ban đầu của **Attach · Gắn** là 1, của **Grab · Nắm** là 0. Với cả hai, chọn một locator, nút biến đổi hoặc khớp không dùng chung thể hiện rồi nhấp **Dùng vùng chọn hiện tại**. Liên kết dùng phép biến đổi của mục tiêu ở khung tạo ràng buộc, kể cả khi chọn mục tiêu vào lúc khác. Mỗi đỉnh giữ độ lệch riêng. Nếu đang hiển thị bộ nhớ đệm cũ hợp lệ, vị trí gắn được lấy từ tư thế đang thấy. Với Grab, **Hệ số độ cứng khi nắm** chỉ điều chỉnh độ cứng của lần nắm này từ 1 đến 4. Giá trị cao hơn có thể khiến vải giãn nhiều hơn và bật lại mạnh hơn. Chọn [chế độ thả](../../Docs/PhysicalJobs.md#grab-stiffness-and-release) trong **Kéo và thả…**. Đường giảm bậc hai và bậc ba giảm lực nhanh hơn ở đầu đoạn. Với **Giảm đối xứng (đường cong S)**, cường độ thay đổi chậm ở hai đầu và nhanh nhất ở giữa. Kiểm tra độ bật lại khi thả. Theo mặc định, các khóa tiếp theo có thể kéo vải trở lại. Với lần thả cuối, chọn **Giữ cường độ 0 sau khi thả đến hết F…**. Tùy chọn này mở rộng phạm vi chỉnh sửa đến cuối mô phỏng. Kiểm tra khoảng khung trước khi bật lại tùy chọn thay thế. Hoàn tác sẽ khôi phục các khóa cũ. Chạy lại mô phỏng để xem chuyển động mới.
- **Goal** bám theo các đỉnh có cùng ID trên một lưới tam giác có hoạt ảnh riêng. Chọn đỉnh vải, tạo Goal, chọn lưới rồi nhấp **Dùng vùng chọn hiện tại**. Giữ ID đỉnh và thứ tự tam giác giống hệt nhau. Mỗi bước con dùng trực tiếp vị trí mục tiêu trong không gian thế giới, không cộng độ lệch khi gắn. Dùng một Goal cho mỗi hình dạng, vẽ trọng số và đặt khóa cường độ riêng. Nếu nhiều mục tiêu mềm tác động lên cùng đỉnh, ảnh hưởng của chúng được cộng lại. Đường màu xanh lá chỉ tới các đỉnh mục tiêu.
- **Surface · Bám mặt** bám theo một lưới tam giác có hoạt ảnh riêng, kể cả khi khác cấu trúc lưới. Tạo ràng buộc này trên các đỉnh vải đã chọn rồi lấy lưới mục tiêu bằng **Dùng vùng chọn hiện tại**. Khoảng hở ban đầu được giữ nguyên. Điều chỉnh **Độ lệch theo pháp tuyến** theo mm nếu cần. Khi **Bán kính giới hạn trượt** bằng 0, mục tiêu chính là điểm gắn. Giá trị dương cho phép trượt cục bộ theo tiếp tuyến với khoảng cách tính bằng mm. Các vòng xanh lá cho biết nơi lực kéo về bắt đầu tác dụng. Dùng bán kính nhỏ trên bề mặt cong và thêm vật va chạm riêng để tạo tiếp xúc. [Gắn bề mặt và trượt](../../Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- **Hold · Đỡ một chiều** bắt đầu ở cường độ 0. Chọn một bộ điều khiển cứng có trục +Y cục bộ hướng về phía tự do. Độ cao đã gắn của từng điểm đi theo phép tịnh tiến và xoay của bộ điều khiển. Vải vẫn có thể trượt ngang và nhấc khỏi mặt đỡ. Dùng **Kéo và thả…** để tăng dần lực khi vào tư thế rồi giữ đến hết khung cuối. Kiểm tra đường viền và sử dụng hình học va chạm riêng biệt cho tiếp xúc. [Đỡ gấu áo đang chuyển động](../../Docs/ShotReview.md#hold-a-moving-hem)
- **Bám theo hoạt ảnh** điều khiển vùng đã chọn theo lưới đầu vào có hoạt ảnh. Tô trọng số cho vùng chọn hoặc toàn bộ trang phục rồi đặt cường độ.

Dùng **Tạm ngừng tác dụng lực** trên Pin, Attach, Grab, Goal, Surface hoặc Hold để ghi mọi bước với cường độ bằng 0. Đường cong hoạt ảnh, trọng số, chuyển động mục tiêu và tiếp xúc vẫn giữ nguyên. Ô bị làm mờ hiển thị giá trị đã lưu. Bỏ chọn để khôi phục. Kiểm tra lại đầu vào và chạy một lần mô phỏng mới cho mỗi phép so sánh. Trạng thái bật tắt được lưu dưới dạng `pyrConstraint.muteStrength` và có thể hoàn tác. Thiết lập áp dụng cho toàn bộ bản ghi. Nếu muốn thả ở một khung cụ thể, dùng đường cong cường độ.

Dùng **K** để đặt khóa cường độ. Nếu cường độ đã có hoạt ảnh, thay đổi giá trị trong Physics Manager sẽ đặt khóa ở khung hiện tại. Chỉnh đường cong trong Graph Editor của Maya. Cường độ bằng 0 sẽ thả mục tiêu và giữ vận tốc mô phỏng. Trọng số tĩnh và cường độ lấy mẫu nằm trong khoảng [0, 1]. Tích của chúng là hệ số nhân năng lượng ràng buộc vị trí mềm. Ảnh hưởng của các mục tiêu tác động lên cùng một điểm được cộng lại. Kiểm tra sai số bám theo của từng mục tiêu trong `drives.csv`. Bộ giải lấy mẫu ở mỗi bước con. Khi thứ tự tam giác thay đổi, phải gắn lại và đặt trọng số mới. Thao tác vẽ trọng số hay chỉnh đường cong đều không tự khởi chạy mô phỏng.

### May các mảnh vải và tháo đường may

Mở **Ràng buộc → Stitch · Đường may** hoặc **Pyrrha > Create Constraint > Stitch…**. Chọn một chuỗi cạnh hở và nhấp **Lưu bên A**. Chọn chuỗi thứ hai và nhấp **May vào B**. Để đính một mũi, dùng một đỉnh ở mỗi bên. Mặc định số điểm hai bên phải bằng nhau. Nếu khác nhau, bật **Khớp theo độ dài cung** trước khi tạo đường may. Đảm bảo hai bên không chung đỉnh. Kiểm tra các đường xanh dương trên thẻ **Gỡ lỗi** và dùng **Đảo thứ tự bên B** nếu chúng bắt chéo nhau.

Chỉ may chỉ tạo lực kéo. Giá trị **Chiều dài chùng** tính bằng mm và có xét độ dày của vải khi bật tự tiếp xúc. Thời gian **Độ trễ** tính từ lúc bắt đầu mô phỏng. Thông số **Siết** điều khiển quá trình siết, còn **Kéo khóa** phân bố quá trình này dọc đường may. Giá trị âm của **Kéo khóa** đảo ngược thứ tự. Đặt **Giữ** lớn hơn 0 để tháo đường may sau đúng số khung đó kể từ lúc khép lại. Giá trị 0 giữ nguyên đường may. Cấu trúc lưới không đổi. Mô phỏng lại sau khi chỉnh sửa. Để may hai trang phục lại với nhau, chọn **Mô phỏng cặp…**. Dùng cùng thông số biến dạng dẻo khi uốn, bật tự tiếp xúc cho cả hai và chọn cách khởi đầu **Chuẩn**. Xem [thiết lập và lệnh đường may](../../Docs/PhysicalJobs.md#stitching).

### Hiện ràng buộc khi phát lại

Trên thẻ **Gỡ lỗi**, bật **Hiện ràng buộc** cho trang phục hiện tại. Dùng khung nhìn Viewport 2.0 tiêu chuẩn. Bạn có thể chuyển thẻ, đổi vùng chọn hoặc phát hoạt ảnh mà không cần vào chế độ vẽ.

- Màu đỏ đánh dấu các đỉnh cố định. Việc cố định đỉnh được ưu tiên hơn ràng buộc mềm.
- Màu vàng đánh dấu đỉnh Pin hiện tại. Khi nó di chuyển xa khỏi vị trí liên kết trong không gian thế giới, một dấu thập màu cam sẽ đánh dấu điểm cố định đó và một đường đứt nét màu vàng nối nó với đỉnh.
- Với Hold, đường màu xanh lá cho biết phần độ cao còn thiếu dọc theo trục +Y cục bộ.
- Màu xanh lá đánh dấu Grab và Attach. Đường liền màu xanh lá nối các đỉnh đang hiển thị với mục tiêu hiện tại, bao gồm độ lệch khi gắn. Đường nét đứt nối tâm có trọng số của các mục tiêu này với gốc tọa độ của bộ điều khiển. Các điểm cuối trùng nhau không có đường nối.
- Đỉnh có trọng số dương được đánh dấu. Độ sáng thay đổi theo tích của trọng số và cường độ hiện tại. Dấu rỗng mờ cho biết cường độ bằng 0. Các nhóm dày đặc dùng chấm nhỏ và hình thoi rỗng. Dùng **Vẽ trọng số** để kiểm tra riêng một kênh hoặc bản đồ bám theo đầu vào.

Lớp phủ đọc thiết lập hiện tại trên lưới mô phỏng đang hiển thị. Sau khi sửa ràng buộc, hãy mô phỏng lại và gắn bộ nhớ đệm mới để cập nhật chuyển động. Lớp phủ bỏ qua khung nhìn đang dùng chế độ ghi đè kết xuất khác. Lớp phủ đóng cùng Physics Manager và được đặt lại khi bạn mở hoặc tạo cảnh.

### Kiểm tra hoặc cập nhật liên kết

Chọn Pin, Attach, Grab hoặc Hold trên thẻ **Ràng buộc**. Dùng **Đi đến khung gắn** để trở về khung gắn ban đầu. Chọn hoạt ảnh đầu vào hoặc gắn bộ nhớ đệm phù hợp rồi nhấp **Kiểm tra liên kết**. Kiểm tra nguồn, khung lấy mẫu và các bước con. Tại đúng thời điểm lấy mẫu, bạn thấy tư thế đã ghi ở thời điểm đó. Giữa hai mẫu, chế độ mặc định giữ tư thế của bước con trước. Với bộ nhớ đệm thông thường, chế độ này giữ khung nguyên trước đó. Khi bật nội suy, hãy kiểm tra cả hai thời điểm nguồn và tỉ lệ nội suy trước khi dùng tư thế đang hiển thị. Vẫn có thể dùng bộ nhớ đệm của lần mô phỏng trước nếu cần đúng tư thế đó.

Bảng hiển thị khoảng cách tính bằng mm từ các vị trí đã lưu trong không gian thế giới đến bề mặt vải đang hiển thị, kể cả đỉnh thay đổi nhiều nhất. RMS dùng trọng số đã vẽ, trừ hàng tính cho toàn bộ vải. Hai hàng cuối so sánh tư thế đang hiển thị với mục tiêu hiện tại và mục tiêu sau cập nhật, trước khi áp dụng cường độ. Nếu bộ điều khiển thay đổi ở khung gắn, độ lệch có thể vẫn còn dù đã cập nhật các điểm. Chỉ chọn lại mục tiêu nếu bạn muốn thay thế ma trận nghịch đảo của nó.

**Xác nhận cập nhật điểm vải** thay toàn bộ vị trí trong ràng buộc này, kể cả các điểm có trọng số 0 mà sau này bạn có thể vẽ thêm. Thời điểm gắn ban đầu, mục tiêu, trọng số, khóa cường độ và bộ nhớ đệm đang gắn được giữ nguyên. Dùng thao tác hoàn tác và làm lại trong Maya để chuyển giữa hai tập vị trí. Chỉnh sửa này có thể làm thay đổi nếp gấp và tiếp xúc. Hãy mô phỏng một phiên bản riêng để so sánh chuyển động.

Trong tập lệnh, đọc JSON do `cmds.pyrRebindConstraint(constraint=node)` trả về. Sau khi xem số đo, gọi lại chính lệnh này ở cùng khung và truyền giá trị `token` vào đối số `confirm`. Lệnh kiểm tra lại dữ liệu trước khi chỉnh sửa. Nếu bản xem trước đã cũ, cần kiểm tra lại.

## Kiểm tra kết quả hoặc lỗi

Bộ chọn chất lượng chỉ thay đổi số bước con mỗi khung. Các giá trị tự đặt được giữ nguyên. Có thể sửa chính thuộc tính này trong Attribute Editor. Khi mô phỏng thất bại, Physics Manager nhận diện các loại lỗi đã biết. Nếu ID gốc trong cảnh còn hợp lệ, bạn có thể chuyển đến thời điểm và chọn đối tượng được báo lỗi. Bộ nhớ đệm trước đó vẫn được gắn.

Chọn một phiên bản mô phỏng vật lý trên thẻ **Bộ nhớ đệm** rồi nhấp **Xem chỉ số bộ giải** để đọc các bảng tiếp xúc và điều khiển nếu có. Bảng cho biết độ lệch bám theo lớn nhất, khoảng hở nhỏ nhất sau khi trừ các bán kính tiếp xúc, độ phủ và thời điểm thả. So sánh diện tích nghỉ có trọng số và RMS có trọng số theo diện tích giữa các lưới có mật độ khác nhau. Chọn sai số lớn nhất hoặc trọng số đã vẽ tương ứng rồi dùng **Chọn thành phần lưới** để tìm đỉnh đó. Bảng cũ có thể thiếu [cột diện tích và trọng số](../../Docs/PhysicalJobs.md#drive-coverage). Với Hold, các chỉ số [dịch chuyển tiếp tuyến và độ tách khỏi mặt đỡ](../../Docs/PhysicalJobs.md#free-motion-of-a-hold) đo chuyển động được phép so với mục tiêu đang di chuyển. Có thể định vị riêng từng cực đại dương. Các bảng cũ có thể thiếu những số đo này. Dùng **Thống kê đoạn đã chọn** để chỉ xem giai đoạn giữ hoặc thả. Nếu kênh có lúc dùng một phần lực và có lúc đủ lực, bảng sẽ ghi riêng giá trị lớn nhất khi đủ lực. Với phiên bản mô phỏng đồng thời hai trang phục, hãy mở **Khoảng hở giữa hai trang phục… → Chỉ số điều khiển từng trang phục…** để tìm đỉnh gốc trên một trong hai trang phục. Đây là các mẫu rời rạc của bộ giải. Chuyển đến thời điểm giữa hai khung hình không tạo thêm khung hình trong bộ nhớ đệm. Các tệp CSV là bản ghi chẩn đoán, độc lập với việc kiểm tra bộ nhớ đệm vị trí. Tác vụ mô phỏng vật lý mới có vật va chạm sẽ kèm [bản ghi tiếp xúc](../../Docs/ContactRecording.md) gồm mục tiêu và vị trí quan sát được ở các khung nguyên.

Trên thẻ **Bộ nhớ đệm**, dùng **Xem vật va chạm** để kiểm tra phiên bản **đã gắn** trong Viewport 2.0. Nhãn phiên bản trên nút cho biết bản ghi đang xem. Chọn một vật va chạm và một khung nguyên. Màu hồng tím biểu thị hoạt ảnh được lấy mẫu trong lúc chạy. Màu xanh lơ biểu thị bề mặt sau mô phỏng. Đường vàng cho biết độ lệch từ mục tiêu tới vị trí sau mô phỏng. Bạn có thể phóng đại đường này. Cả hai bề mặt và giá trị lớn nhất tính bằng mm vẫn giữ tỉ lệ thực. Khi hiển thị đồng thời, mỗi cạnh được chia thành hai đoạn cho hai bề mặt. Dùng **Chỉ giá trị lớn nhất** để chỉ hiện vectơ lớn nhất. Nhấn **Q** để thoát. Nếu dữ liệu tiếp xúc bị thiếu hoặc hỏng, kết quả mô phỏng vải vẫn có giá trị.

## Vẽ bản đồ trọng số

Dùng **Pyrrha > Paint Weights** để chọn **Bám theo hoạt ảnh** hoặc một ràng buộc cụ thể của trang phục đang dùng. Mỗi mục có tên nút và mục tiêu liên kết nếu có. Bạn cũng có thể chọn **Vẽ trọng số** trên trang **Ràng buộc**. Công cụ tạm hiển thị trọng số theo thang xám trên lưới kết quả mô phỏng trong Viewport 2.0. Bộ màu của lưới, vật liệu và lịch sử dựng hình không thay đổi.

- Vòng ngoài biểu thị bán kính tính bằng cm. Vòng trong là vùng có độ đục tối đa. Tác dụng của cọ giảm dần dọc các cạnh lưới tính từ tam giác nơi đặt cọ. Dùng **Chỉ đỉnh đã chọn** để giới hạn chỉnh sửa ở các đỉnh trên trang phục này đã chọn trước khi mở công cụ.
- Chọn thay thế, cộng giá trị dương hoặc âm, hay làm mịn. Mỗi nét vẽ lấy độ phủ lớn nhất ở từng đỉnh. Di chuyển cọ chậm không khiến cùng một dấu cọ được áp dụng nhiều lần.
- Kéo để xem trước rồi thả để ghi một nét có thể hoàn tác. Nhấn **Esc** để hủy nét đang vẽ hoặc **Q** để thoát và khôi phục vùng chọn. Chuyển kênh trong Physics Manager. Sau khi sửa, hãy kiểm tra lại bộ nhớ đệm hiện có. Khi bắt đầu thu dữ liệu, công cụ cũng thoát chế độ vẽ.
- Chỉ có thể chọn trên lưới kết quả mô phỏng. Hãy cô lập đối tượng để các hình khác trong cảnh không che khuất nó.

## Truyền biến dạng sang lưới hiển thị

Chọn một lưới đa giác độc lập và gắn vào vải bằng `cmds.pyrBindWrap(cloth="Jersey_Cloth")`. Kết quả giữ thứ tự đỉnh, UVs, nhóm vật liệu và hoạt ảnh của mục tiêu. Ánh xạ từng đỉnh được cố định ở khung bắt đầu mô phỏng. Luôn kiểm tra khoảng hở trên lưới cuối. Xem [Truyền biến dạng sang lưới hiển thị riêng trong Maya](../../Docs/MayaWrap.md) để biết các lệnh, giới hạn và cách kiểm tra kết quả.

## Xuất chuỗi biến dạng

Dùng **Pyrrha > Export Deformation…** hoặc thẻ **Đầu ra** trong Physics Manager. Xuất vải có bộ nhớ đệm đang gắn hoặc lưới hiển thị. Kết quả giữ ổn định chỉ số đa giác và UV, ghi cách chia tam giác tại từng mẫu cùng các phép biến đổi và có thể kèm đầu vào ở khung gắn. Trong [hướng dẫn về chuỗi biến dạng](../../Docs/Sequence.md), bạn sẽ tìm thấy các lệnh Maya, quy tắc kiểm tra, cấu trúc dữ liệu nhị phân và trình đọc Python độc lập. Đọc [hướng dẫn Alembic](../../Docs/Alembic.md) để biết cách chuyển đổi và đọc lại độc lập bằng trình thông dịch Python đi kèm Maya 2022 hoặc 2025. Dùng `Tools/Preview-Alembic.ps1 -MayaVersion 2022` hoặc `Tools/Preview-Alembic.ps1 -MayaVersion 2025` để xem một bản xuất đã kiểm tra hoặc đặt hai bản cạnh nhau để đối chiếu mà không cần nạp mô-đun Pyrrha cho Maya.

## Cảnh kiểm thử nhấc gấu áo

Sau khi cài tiến trình tính toán gốc, đặt `MAYA_MODULE_PATH` thành đường dẫn đến thư mục chứa mô-đun đã chuẩn bị và `PYRRHA_TEST_PROJECT` thành đường dẫn đến dự án thử nghiệm có thể bỏ đi. Chạy `Tests/Maya/hem_demo.py` bằng mayapy của Maya 2022 hoặc 2025. Tập lệnh tạo áo đã gắn với bộ xương, thân người và lưới đại diện cho lòng bàn tay có hoạt ảnh. Mặc định mỗi lần chạy tạo bốn cảnh nhị phân trong `scenes/HemLift_<id>` và một thư mục tương ứng ở `data` chứa danh sách tác vụ và số đo. Bài kiểm tra chuẩn dùng 30 fps, sáu bước con mỗi khung và tỉ lệ cường độ điều khiển cơ thể là 4000. Các thiết lập này dành riêng cho cảnh thử nghiệm này.

So sánh cảnh nhấc gấu áo và cảnh thả trễ ở khung 87. Biến thể thứ ba chỉ thay đổi độ phủ của cọ. Tập lệnh kiểm tra các mục tiêu chung ở mọi bước con, chuyển động sau khi thả, độ bám theo của bề mặt tiếp xúc, mã kiểm tra từng khung và chế độ phát lại khi mở lại cảnh. Chạy `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` hoặc `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>` để lấy ảnh khung nhìn tương ứng. Dùng lại lệnh trên với `-Suite ContactView` trên bộ bốn cảnh mẫu để kiểm tra hiển thị, khả năng cô lập lỗi và việc dọn dẹp.

Để mô phỏng với lưới dày hơn, thêm `--segments 4 --pair` vào lệnh mayapy. Mỗi cạnh ở trạng thái nghỉ được chia thành bốn đoạn, tạo ra 12462 đỉnh theo cấu hình mặc định. Tập lệnh chạy hai biến thể tự do và nhấc gấu áo. Dùng `--method mas` để bật MAS cho mọi biến thể của bộ mẫu mới. Các đỉnh gốc của trang phục giữ nguyên ID. Để các đầu vào vẫn so sánh được, công cụ lưu quan hệ giữa tam giác mới và tam giác gốc, nội suy trọng số skinning và cổ áo, đồng thời dùng chỉ số riêng cho UVs. Độ phủ của cọ được tính trên từng bề mặt mới sau khi vải ổn định. Hãy kiểm tra độ phủ trước khi so sánh chuyển động. Nếu có nvidia-smi, báo cáo thời gian còn ghi các mẫu mức sử dụng bộ nhớ **trên toàn thiết bị**.

Chạy `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>` bằng bản cài Python riêng có [NumPy](https://numpy.org/). Phép phân tích tùy chọn so sánh các lần mô phỏng độc lập. Khi đo chuyển động bên trong một tam giác của lưới thưa, công cụ chỉ dùng kết quả mô phỏng lưới dày. Dự án không phân phối NumPy hoặc nạp thư viện này vào Maya.

## Xác minh bổ sung

- Các bài kiểm tra giao tiếp với chương trình xử lý dùng trình thông dịch Python 3.7+ riêng và thư viện chuẩn. Nếu biên dịch với `-DBUILD_TESTING=OFF`, không cần trình thông dịch này.
- Chương trình tùy chọn `ClearanceProbe <job directory> <new.csv> [stride]` đo khoảng cách tiếp xúc ở các khung nguyên đã lưu đủ dữ liệu của hai bề mặt. Chương trình kiểm tra riêng từng cặp ID tam giác trả về.
- Các bài kiểm tra Maya tạo dự án con tạm thời. Bộ kiểm tra CTest bao gồm đồ thị cảnh, lấy mẫu, xử lý lỗi, thực thi bất đồng bộ và truy cập ngẫu nhiên.
- Để kiểm tra giao diện tùy chọn, mở một tiến trình PowerShell mới và chạy `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` hoặc `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1`. Tập lệnh tự mở và đóng một phiên Maya riêng. Lặp lại với `-Scale 1.5` để kiểm tra giao diện phóng to. Dùng `-Suite Languages` để kiểm tra mọi ngôn ngữ của bảng, bố cục hẹp và các tùy chọn đã lưu. Dùng `-Physics -Suite Environment` để kiểm tra trọng lực, các tùy chọn tiếp xúc và so sánh với thiết lập đã ghi. Thêm `-Physics` vào bộ kiểm tra đầy đủ để kiểm tra cả CUDA và phát lại tiếp xúc. Thêm `-Suite Paint` để thử thao tác trực tiếp trong Viewport 2.0, lớp phủ và lưới lớn. Nhật ký và ảnh chụp được lưu trong dự án thử nghiệm.
- Chạy `Tests/Maya/benchmark.py` bằng mayapy của Maya 2022 hoặc 2025 và thêm mô-đun đã chuẩn bị vào `MAYA_MODULE_PATH`. Có thể truyền thêm một đối số để đặt tên tệp JSON mới dùng cho báo cáo. Phép đo bao gồm quy trình chẩn đoán với 100000 điểm và cả thao tác I/O của ứng dụng chủ.

## Cấu trúc mã nguồn

- `Source/CPP/PyrrhaCore` chứa mã C++ dùng chung cho cả hai bản dựng, độc lập với ứng dụng chủ.
- `Source/CPP/PyrrhaWorker` chứa chương trình độc lập được biên dịch không cần Maya.
- `Source/CPP/PyrrhaBake` đảm nhiệm việc kiểm tra trên CPU, xuất PNG tuyến tính và kiểm tra theo lô.
- `Source/CPP/PyrrhaUipc` chứa bộ điều hợp C++20 tùy chọn cho mô phỏng trực tiếp bằng CUDA.
- `Source/CPP/PyrrhaMaya` chứa bộ điều hợp Maya SDK, được biên dịch không cần thư viện bộ giải.
- `Source/Python/pyrrha_physics` và `Source/MEL` chứa tập lệnh và mẫu cho Maya.
- `Packaging`, `cmake` và `Tests` chứa cấu hình đóng gói mô-đun, quy tắc biên dịch và các bài kiểm tra.

## Mã nguồn của bên thứ ba

[JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0) được cung cấp dưới dạng một tệp tiêu đề duy nhất. Tệp [MIT license](../../Source/CPP/ThirdParty/nlohmann/LICENSE.MIT) được cài trong thư mục giấy phép của mô-đun.

[libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) được cố định ở một phiên bản cụ thể dưới dạng mô-đun con Git cho chương trình xử lý CUDA tùy chọn. Dùng lệnh sau để lấy mã nguồn của phiên bản đó.

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

Mô-đun đã chuẩn bị không kèm libuipc. Mã nguồn đó vẫn chịu các điều khoản của [Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE), [NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) và từng tệp trong dự án gốc, bao gồm MPL-2.0 cho bộ giải trị riêng phát triển từ Eigen. Maya SDK là thành phần phụ thuộc bên ngoài.
