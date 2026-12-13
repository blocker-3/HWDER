#include "catalog_game_sources.h"
#include "fs/nsp.h"
#include <algorithm>
#include <cstring>
#include <filesystem>
#include <iterator>
#include <set>
#include <stdexcept>
#include <cstdio>

namespace gpu::catalog {
namespace {
// These local game files were verified to contain raw NVN programs inside G2S
// archive entries. Their .gz suffix does not imply a gzip stream. A scan of the whole
// RomFS (2026-10-23, base game v0) found raw programs in exactly these 28 files: the
// four shared archives, every stage's terrain archive, the effect and post-effect
// archives and StageNature. Compressed or relocated variants remain unresolved.
// The shared archives come first, so a program that also sits in a stage archive
// is located in the archive every stage loads.
constexpr const char* resources[] = {
    "data/action/shader/Normal.bin.gz", "data/deferred/DeferredShader.bin.gz",
    "data/shadow/ShadowShader.bin.gz", "data/stage/common/StageShader.bin.gz",
    "data/stage/common/StageNature.bin.gz", "data/effect/g1s.bin"
};
// Families of files, one per stage or effect set: <prefix>*<suffix> with no further '/'.
constexpr struct { const char* prefix; const char* suffix; } families[] = {
    {"data/stage/terrain/", "-Terrain.bin.gz"}, {"data/posteffect/", ".kps"}
};
bool family(const std::string& name,const char* prefix,const char* suffix){
    const size_t p=strlen(prefix),s=strlen(suffix);
    return name.size()>p+s && name.compare(0,p,prefix)==0 && name.compare(name.size()-s,s,suffix)==0 &&
           name.find('/',p)==std::string::npos;
}
int priority(const std::string& name){
    for(size_t i=0;i<std::size(resources);i++)if(name==resources[i])return int(i);
    for(const auto& f:families)if(family(name,f.prefix,f.suffix))return int(std::size(resources));
    return -1;
}
bool wanted(const std::string& name){return priority(name)>=0;}
u32 word(const std::vector<u8>& b,u64 off){if(off>b.size() || b.size()-size_t(off)<4)throw std::runtime_error("RomFS word");u32 v;std::memcpy(&v,b.data()+off,4);return v;}
u64 wide(const std::vector<u8>& b,u64 off){return u64(word(b,off))|(u64(word(b,off+4))<<32);}
std::string name(const std::vector<u8>& b,u32 off,u32 header,u32 len){
    if(len>256 || u64(off)+header+len>b.size())throw std::runtime_error("RomFS name");
    return std::string((const char*)b.data()+off+header,len);
}
bool host_path(const std::string& root,const std::string& name,std::filesystem::path& out) {
    if(!safe_resource(name) || !wanted(name))return false;
    std::error_code error;auto base=std::filesystem::canonical(std::filesystem::u8path(root),error);if(error)return false;
    auto resolved=std::filesystem::canonical(base/std::filesystem::u8path(name),error);if(error)return false;
    auto rel=resolved.lexically_relative(base);if(rel.empty() || *rel.begin()=="..")return false;
    out=resolved;return true;
}
FILE* open_resource(const std::filesystem::path& path) {
#ifdef _WIN32
    return _wfopen(path.c_str(),L"rb");
#else
    return fopen(path.c_str(),"rb");
#endif
}
bool seek_resource(FILE* file,u64 offset) {
#ifdef _WIN32
    return _fseeki64(file,offset,SEEK_SET)==0;
#else
    // Selected resources are bounded to 64 MiB, including on 32-bit hosts.
    return offset<=64*1024*1024 && fseeko(file,static_cast<off_t>(offset),SEEK_SET)==0;
#endif
}
} // namespace
bool GameSources::resource(const Resource& file,std::vector<u8>& out) const {
    if(file.size>64*1024*1024)return false;
    std::vector<u8> bytes(size_t(file.size));
    if(nsp_) {if(!hwfs::nsp::active() || !hwfs::nsp::romfs_read(file.offset,bytes.data(),file.size))return false;}
    else {
        std::filesystem::path path;if(!host_path(root_,file.name,path))return false;
        FILE* f=open_resource(path);if(!f)return false;
        bool ok=fread(bytes.data(),1,bytes.size(),f)==bytes.size() && fgetc(f)==EOF;fclose(f);if(!ok)return false;
    }
    out=std::move(bytes);return true;
}
bool GameSources::index(const std::set<std::string>* only) {
    files_.clear();shaders_.clear();nsp_=hwfs::nsp::active();root_=hw_romfs_path();
    auto selected=[&](const std::string& name){return wanted(name) && (!only || only->count(name));};
    try {
        if(nsp_) {
            const u64 size=hwfs::nsp::romfs_size();std::vector<u8> h(80);
            if(!hwfs::nsp::romfs_read(0,h.data(),80) || wide(h,0)!=80)return false;
            auto table=[&](u64 off,u64 count){
                if(count>16*1024*1024 || off>size || count>size-off)throw std::runtime_error("RomFS table");
                std::vector<u8> b(static_cast<size_t>(count));if(!hwfs::nsp::romfs_read(off,b.data(),count))throw std::runtime_error("RomFS read");return b;
            };
            auto dirs=table(wide(h,24),wide(h,32)), files=table(wide(h,56),wide(h,64));const u64 data=wide(h,72);
            std::set<u32> visited_dirs,visited_files;
            std::function<void(u32,std::string,u32)> walk=[&](u32 d,std::string path,u32 depth){
                if(depth>64 || visited_dirs.size()>100000 || !visited_dirs.insert(d).second)throw std::runtime_error("RomFS cycle");
                const auto nm=name(dirs,d,24,word(dirs,u64(d)+20));if(!nm.empty()){path+=nm;path+='/';}
                u32 f=word(dirs,u64(d)+12);
                while(f!=~0u) {
                    if(visited_files.size()>100000 || !visited_files.insert(f).second)throw std::runtime_error("RomFS file cycle");
                    auto path_name=path+name(files,f,32,word(files,u64(f)+28));
                    u64 off=wide(files,u64(f)+8), count=wide(files,u64(f)+16);
                    if(data>size || off>size-data || count>size-data-off)throw std::runtime_error("RomFS file bounds");
                    if(selected(path_name))files_.push_back({path_name,data+off,count});
                    f=word(files,u64(f)+4);
                }
                u32 child=word(dirs,u64(d)+8);
                while(child!=~0u){walk(child,path,depth+1);child=word(dirs,u64(child)+4);}
            };
            walk(0,"",0);
        } else {
            std::vector<std::string> names(std::begin(resources),std::end(resources));
            for(const auto& f:families) {  // list each family's folder; nothing outside it is opened
                std::filesystem::path folder;std::error_code error;
                const std::string dir=std::string(f.prefix,strlen(f.prefix)-1);
                auto base=std::filesystem::canonical(std::filesystem::u8path(root_),error);if(error)continue;
                folder=base/std::filesystem::u8path(dir);
                for(const auto& entry:std::filesystem::directory_iterator(folder,error)) {
                    const auto leaf=entry.path().filename().u8string();
                    const auto name=dir+"/"+std::string(leaf.begin(),leaf.end());
                    if(entry.is_regular_file(error) && family(name,f.prefix,f.suffix))names.push_back(name);
                }
            }
            for(const auto& r:names) {
                if(!selected(r))continue;
                std::filesystem::path path;if(!host_path(root_,r,path))continue;
                std::error_code error;u64 size=std::filesystem::file_size(path,error);if(!error)files_.push_back({r,0,size});
            }
        }
        std::stable_sort(files_.begin(),files_.end(),[](const Resource& a,const Resource& b){return priority(a.name)<priority(b.name);});
        size_t with_programs=0;
        for(const auto& file:files_) {
            std::vector<u8> bytes;if(!resource(file,bytes))continue;
            size_t found=0;
            // G2S entries can start at any byte offset, including within the
            // game's .gz-named archives. No word alignment is guaranteed.
            for(size_t off=0;off+0x90<=bytes.size();++off) {
                const void* next=memchr(bytes.data()+off,0x78,bytes.size()-0x90+1-off);  // first byte of 0x12345678
                if(!next)break;
                off=size_t((const u8*)next-bytes.data());
                if(word(bytes,off)!=0x12345678)continue;
                const u32 stage=(word(bytes,off+0x30)>>10)&15;u32 length=0;Digest hash{};
                if(!source_identity(bytes.data()+off+0x30,bytes.size()-off-0x30,stage,length,hash))continue;
                if(shaders_.size()>=16384)throw std::runtime_error("source count");
                shaders_.push_back({file.name,u64(off+0x30),length,hash});++found;
            }
            if(found)++with_programs;
            if(files_.size()<=8)hw_log("catalog: local resource %s: %zu raw NVN programs (no code exported)",file.name.c_str(),found);
        }
        hw_log("catalog: indexed %zu local shader identities from %zu of %zu selected game resources (no code exported)",
               shaders_.size(),with_programs,files_.size());
        return !shaders_.empty();
    }catch(const std::exception& e){files_.clear();shaders_.clear();hw_log("catalog: source index unavailable: %s",e.what());return false;}
}
bool GameSources::locate(const u8* bytes,size_t available,u32 stage,Locator& out)const {
    u32 size=0;Digest hash{};if(!source_identity(bytes,available,stage,size,hash))return false;
    for(const auto& locator:shaders_)if(locator.size==size && locator.sha256==hash){out=locator;return true;}
    return false;
}
bool GameSources::read(const Locator& locator,std::vector<u8>& out)const {
    if(!safe_resource(locator.resource) || !wanted(locator.resource) || locator.size>kMaxSourceBytes)return false;
    for(const auto& file:files_)if(file.name==locator.resource) {
        if(locator.offset>file.size || locator.size>file.size-locator.offset)return false;
        std::vector<u8> bytes(locator.size);
        // Fresh read on every resolution, never the indexing buffer or a shader cache.
        if(nsp_) {if(!hwfs::nsp::romfs_read(file.offset+locator.offset,bytes.data(),bytes.size()))return false;}
        else {
            std::filesystem::path path;if(!host_path(root_,file.name,path))return false;
            FILE* f=open_resource(path);if(!f)return false;
            bool ok=seek_resource(f,locator.offset) && fread(bytes.data(),1,bytes.size(),f)==bytes.size();fclose(f);if(!ok)return false;
        }
        out=std::move(bytes);return true;
    }
    return false;
}
bool GameSources::verify()const {
    for(const auto& l:shaders_) {
        std::vector<u8> bytes;u32 size=0;Digest hash{};
        if(!read(l,bytes) || bytes.size()<4)return false;
        u32 header;std::memcpy(&header,bytes.data(),4);
        if(!source_identity(bytes.data(),bytes.size(),(header>>10)&15,size,hash) || size!=l.size || hash!=l.sha256)return false;
    }
    return !shaders_.empty();
}
} // namespace gpu::catalog
