#pragma once
#include <atomic>
#include <thread>
#include <chrono>
#include <algorithm>
#include <vector>
#include <cmath>
#include <memory>
#include <ctime>
#include <array>
// Wall time includes waits and descheduling; thread CPU time does not.
static double threadCpuUs() noexcept {
#if defined(CLOCK_THREAD_CPUTIME_ID)
    timespec t{};if(clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t)==0)return double(t.tv_sec)*1e6+double(t.tv_nsec)/1000.;
#endif
    return -1.;
}
struct GuiActivity {
    std::atomic<unsigned>& epoch;
    explicit GuiActivity(std::atomic<unsigned>& e):epoch(e){++epoch;}
    ~GuiActivity(){++epoch;}
};
// Test-only paced callback thread, never part of the production target.
static int stressRun(const juce::File& out,int seconds,int rate,int block,int count,const juce::String& mode="cycle",const juce::String& rack="full"){
    using Clock=std::chrono::steady_clock;using namespace juce;
    if(seconds<3||seconds>1800||rate<44100||rate>192000||block<32||block>2048||count<1||count>4||(rack!="full"&&rack!="without-tune")||(mode!="cycle"&&mode!="static"&&mode!="none")||out.getChildFile("stress.json").exists()||out.getChildFile("live-start.png").exists()||out.getChildFile("live-end.png").exists())return 2;
    std::vector<std::unique_ptr<SkellierProcessor>> processors;
    for(int i=0;i<count;++i){auto p=std::make_unique<SkellierProcessor>();p->applyFactory(7);if(rack=="without-tune")for(int slot=skl::kNumSlots-1;slot>=0;--slot)if(p->slotType(slot)==skl::Tune)p->removeSlot(slot);p->prepareToPlay(rate,block);processors.push_back(std::move(p));}
    std::atomic<bool> stop{false},finished{false};std::atomic<unsigned> guiEpoch{0};
    const auto budget=1e6*block/rate;const auto planned=int(std::ceil(seconds*double(rate)/block));
    std::vector<double> durations;durations.reserve(size_t(planned));
    std::vector<double> cpuTimes;cpuTimes.reserve(size_t(planned));
    int misses=0,late=0,bad=0,clips=0,cpuMisses=0,wallOnly=0,guiMisses=0,guiBlocks=0,reanchors=0;float peak=0;
    struct Miss {int block;double wall,cpu;bool gui;std::array<double,4> instanceCpu;};
    std::array<Miss,128> events{};size_t eventCount=0;
    const auto runStart=Clock::now();
    std::thread audio([&]{
        AudioBuffer<float> buffer(2,block);MidiBuffer midi;double phase=0;
        auto next=Clock::now();const auto period=std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(double(block)/rate));
        for(int n=0;n<planned&&!stop.load();++n){
            if(std::chrono::duration<double,std::micro>(Clock::now()-next).count()>budget)++late;
            const auto epoch=guiEpoch.load();double elapsed=0.,cpu=0.;const double initial=phase;std::array<double,4> instanceCpu{};size_t instanceIndex=0;
            for(auto& p:processors){
                phase=initial;for(int j=0;j<block;++j){const float s=.13f*std::sin(phase)+.04f*std::sin(phase*5);phase+=6.283185307179586*173/rate;if(phase>6.283185307179586)phase-=6.283185307179586;buffer.setSample(0,j,s);buffer.setSample(1,j,.83f*s);}
                midi.clear();const auto c0=threadCpuUs();auto t=Clock::now();p->processBlock(buffer,midi);elapsed+=std::chrono::duration<double,std::micro>(Clock::now()-t).count();const auto c1=threadCpuUs();const auto cost=c0<0||c1<0?-1.:std::max(0.,c1-c0);instanceCpu[instanceIndex++]=cost;if(cost<0||cpu<0)cpu=-1.;else cpu+=cost;
                for(int c=0;c<2;++c)for(int j=0;j<block;++j){auto s=buffer.getSample(c,j);if(!std::isfinite(s)){++bad;continue;}peak=std::max(peak,std::abs(s));if(std::abs(s)>1.f)++clips;}
            }
            const bool gui=(epoch&1u)||epoch!=guiEpoch.load();guiBlocks+=gui;
            durations.push_back(elapsed);if(cpu>=0)cpuTimes.push_back(cpu);
            if(elapsed>budget){if(eventCount<events.size())events[eventCount++]={n,elapsed,cpu,gui,instanceCpu};++misses;guiMisses+=gui;if(cpu>=0){if(cpu>budget)++cpuMisses;else ++wallOnly;}}
            next+=period;if(Clock::now()>next+period){next=Clock::now();++reanchors;}std::this_thread::sleep_until(next);
        }finished.store(true);
    });
    struct Join{std::atomic<bool>& stop;std::thread& thread;~Join(){stop.store(true);if(thread.joinable())thread.join();}}join{stop,audio};
    struct Tick:Timer{std::function<void()> f;void timerCallback()override{f();}}timer;
    std::unique_ptr<SkellierEditor> editor;int opens=0,closes=0;double maxOpen=0,maxClose=0;bool frameOK=true;StringArray errors;
    auto snap=[&](const char* name){GuiActivity activity(guiEpoch);auto image=editor->createComponentSnapshot(editor->getLocalBounds(),true,1.f);FileOutputStream stream(out.getChildFile(name));return image.isValid()&&stream.openedOk()&&PNGImageFormat().writeImageToStream(image,stream);};
    auto close=[&]{if(editor){GuiActivity activity(guiEpoch);auto t=Clock::now();editor.reset();maxClose=std::max(maxClose,std::chrono::duration<double,std::milli>(Clock::now()-t).count());++closes;}};
    timer.f=[&]{try{
        if(finished.load()){if(mode=="static"&&editor)frameOK=snap("live-end.png")&&frameOK;close();MessageManager::getInstance()->stopDispatchLoop();return;}
        if(mode=="none")return;
        if(mode=="static"&&editor)return;
        if(editor){if(opens==1)frameOK=snap("live-start.png")&&frameOK;else if(opens==2)frameOK=snap("live-end.png")&&frameOK;close();}
        else{{GuiActivity activity(guiEpoch);auto t=Clock::now();editor=std::make_unique<SkellierEditor>(*processors[0]);maxOpen=std::max(maxOpen,std::chrono::duration<double,std::milli>(Clock::now()-t).count());++opens;}if(mode=="static")frameOK=snap("live-start.png")&&frameOK;}
    }catch(const std::exception& e){errors.add(e.what());stop.store(true);MessageManager::getInstance()->stopDispatchLoop();}};
    timer.startTimer(250);MessageManager::getInstance()->runDispatchLoop();timer.stopTimer();stop.store(true);audio.join();close();
    for(auto& p:processors)p->releaseResources();
    std::sort(durations.begin(),durations.end());auto pct=[&](double q){return durations.empty()?0.:durations[size_t(std::ceil(q*durations.size()))-1];};
    std::sort(cpuTimes.begin(),cpuTimes.end());auto cpct=[&](double q){return cpuTimes.empty()?0.:cpuTimes[size_t(std::ceil(q*cpuTimes.size()))-1];};
    auto r=quick4::object();
    Array<var> missEvents;for(size_t i=0;i<eventCount;++i){const auto& event=events[i];auto item=quick4::object();Array<var> per;for(int k=0;k<count;++k)per.add(event.instanceCpu[size_t(k)]);quick4::put(item,"block",event.block);quick4::put(item,"wall_us",event.wall);quick4::put(item,"cpu_us",event.cpu);quick4::put(item,"gui_overlap",event.gui);quick4::put(item,"instance_cpu_us",var(per));missEvents.add(item);}
    quick4::put(r,"overrun_events",var(missEvents));quick4::put(r,"overrun_events_truncated",misses>int(eventCount));quick4::put(r,"rack_variant",rack);
    quick4::put(r,"editor_mode",mode);quick4::put(r,"elapsed_s",std::chrono::duration<double>(Clock::now()-runStart).count());
    quick4::put(r,"thread_cpu_available",cpuTimes.size()==durations.size()&&!durations.empty());quick4::put(r,"cpu_p95_us",cpct(.95));quick4::put(r,"cpu_p99_us",cpct(.99));quick4::put(r,"cpu_max_us",cpct(1));quick4::put(r,"cpu_budget_misses",cpuMisses);quick4::put(r,"wall_only_budget_misses",wallOnly);quick4::put(r,"gui_operation_blocks",guiBlocks);quick4::put(r,"gui_operation_budget_misses",guiMisses);quick4::put(r,"schedule_reanchors",reanchors);
    quick4::put(r,"mode","paced synthetic audio; non-real-time test thread; not DAW or hardware playback");
    quick4::put(r,"sample_rate",rate);quick4::put(r,"block_size",block);quick4::put(r,"instances",count);quick4::put(r,"planned_blocks",planned);quick4::put(r,"blocks",int(durations.size()));
    quick4::put(r,"budget_us",budget);quick4::put(r,"p95_us",pct(.95));quick4::put(r,"p99_us",pct(.99));quick4::put(r,"max_us",pct(1));quick4::put(r,"deadline_misses",misses);quick4::put(r,"late_wakeups",late);
    quick4::put(r,"nonfinite_samples",bad);quick4::put(r,"samples_above_full_scale",clips);quick4::put(r,"peak",peak);quick4::put(r,"editor_opens",opens);quick4::put(r,"editor_closes",closes);quick4::put(r,"max_open_ms",maxOpen);quick4::put(r,"max_close_ms",maxClose);quick4::put(r,"errors",quick4::strings(errors));
    const bool lifecycle=mode=="none"?opens==0&&closes==0:opens==closes&&opens>=(mode=="static"?1:2)&&frameOK&&out.getChildFile("live-start.png").existsAsFile()&&out.getChildFile("live-end.png").existsAsFile();
    bool passed=errors.isEmpty()&&int(durations.size())==planned&&bad==0&&misses==0&&lifecycle;
    quick4::put(r,"passed",passed);return quick4::writeReport(out.getChildFile("stress.json"),r)&&passed?0:1;
}
