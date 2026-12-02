// Positive and negative allocation controls for LeakSanitizer. Test target only.
#include <cstdlib>
#include <cstring>
#include <thread>
int main(int argc,char** argv){
    if(argc!=2 || (std::strcmp(argv[1],"leak") && std::strcmp(argv[1],"clean")))return 2;
    const bool leak=std::strcmp(argv[1],"leak")==0;
    bool allocated=false;
    std::thread worker([&]{
        auto* memory=static_cast<unsigned char*>(std::malloc(4096));
        if(!memory)return;
        allocated=true;
        static_cast<volatile unsigned char*>(memory)[0]=42;
        if(!leak)std::free(memory);
    });
    worker.join();return allocated?0:3;
}
