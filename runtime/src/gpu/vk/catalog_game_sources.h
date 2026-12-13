#pragma once
#include "pipeline_catalog.h"
#include <set>

namespace gpu::catalog {
// Rebuilt from the currently selected NSP/extracted RomFS. Owns metadata only.
class GameSources {
public:
    // only: index just these resources (the ones a loaded catalog names); nullptr indexes every supported one.
    bool index(const std::set<std::string>* only = nullptr);
    bool locate(const u8* bytes, size_t available, u32 stage, Locator& out) const;
    bool read(const Locator&, std::vector<u8>&) const;
    bool verify() const;  // read-only source-locator roundtrip, writes no code
    size_t count() const { return shaders_.size(); }
private:
    struct Resource { std::string name; u64 offset, size; };
    std::vector<Resource> files_;
    std::vector<Locator> shaders_;
    bool nsp_ = false;
    std::string root_;
    bool resource(const Resource&, std::vector<u8>&) const;
};
} // namespace gpu::catalog
