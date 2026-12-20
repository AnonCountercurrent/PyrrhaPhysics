#include "mesh_io.h"
#include "pose_fit_internal.h"

#include <iomanip>
#include <iostream>

int wmain(int argc, wchar_t** argv)
try
{
    using namespace fixture;
    if (argc != 3 || fs::exists(argv[2])) throw std::runtime_error("GuardProbe input.bin new-result.bin");
    std::ifstream file(argv[1], std::ios::binary);
    Mesh skin(file), body(file);
    validateSurface(skin.points, skin.faces);
    validateSurface(body.points, body.faces);
    auto rest = readVector<float>(file, skin.points.size());
    validateSurface(rest, skin.faces);
    auto count = read<std::uint32_t>(file);
    if (!count || count > 500) throw std::runtime_error("Invalid target count");
    std::ofstream out(argv[2], std::ios::binary);
    std::cout << "iterations,cost\n";
    while (count--)
    {
        double area = read<double>(file), smooth = read<double>(file);
        int limit = read<int>(file);
        double bindArea = read<double>(file), bindEdge = read<double>(file);
        auto goal = readVector<float>(file, skin.points.size());
        GuardSettings options;
        options.projectedArea = area;
        options.bindArea = bindArea;
        options.bindEdge = bindEdge;
        options.smooth = smooth;
        options.steps = limit;
        options.budget = 1.;
        PoseFit report;
        write(out, fitting::restrictTarget(skin.view(), rest, goal, {body.view()}, options, report, {}));
        std::cout << report.steps << ',' << std::setprecision(12) << report.cost << '\n';
    }
    out.close();
    if (!out || file.peek() != EOF) throw std::runtime_error("Fixture stream failed");
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}
