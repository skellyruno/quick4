#pragma once
#include <atomic>
#include <thread>
#include <chrono>
#include <algorithm>
#include <vector>
#include <cmath>
#include <memory>
// Test-only paced callback thread, never part of the production target.
static int stressRun(const juce::File& out,int seconds,int rate,int block,int count){
    using Clock=std::chrono::steady_clock;using namespace juce;
    if(seconds<3||seconds>1800||rate<44100||rate>192000||block<32||block>2048||count<1||count>4||out.getChildFile("stress.json").exists()||out.getChildFile("live-start.png").exists()||out.getChildFile("live-end.png").exists())return 2;
    std::vector<std::unique_ptr<SkellierProcessor>> processors;
    for(int i=0;i<count;++i){auto p=std::make_unique<SkellierProcessor>();p->applyFactory(7);p->prepareToPlay(rate,block);processors.push_back(std::move(p));}
    std::atomic<bool> stop{false},finished{false};
    const auto budget=1e6*block/rate;const auto planned=int(std::ceil(seconds*double(rate)/block));
    std::vector<double> durations;durations.reserve(size_t(planned));
    int misses=0,late=0,bad=0,clips=0;float peak=0;
    std::thread audio([&]{
        AudioBuffer<float> buffer(2,block);MidiBuffer midi;double phase=0;
        auto next=Clock::now();const auto period=std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(double(block)/rate));
        for(int n=0;n<planned&&!stop.load();++n){
            if(std::chrono::duration<double,std::micro>(Clock::now()-next).count()>budget)++late;
            double elapsed=0.;const double initial=phase;
            for(auto& p:processors){
                phase=initial;for(int j=0;j<block;++j){const float s=.13f*std::sin(phase)+.04f*std::sin(phase*5);phase+=6.283185307179586*173/rate;if(phase>6.283185307179586)phase-=6.283185307179586;buffer.setSample(0,j,s);buffer.setSample(1,j,.83f*s);}
                midi.clear();auto t=Clock::now();p->processBlock(buffer,midi);elapsed+=std::chrono::duration<double,std::micro>(Clock::now()-t).count();
                for(int c=0;c<2;++c)for(int j=0;j<block;++j){auto s=buffer.getSample(c,j);if(!std::isfinite(s)){++bad;continue;}peak=std::max(peak,std::abs(s));if(std::abs(s)>1.f)++clips;}
            }
            durations.push_back(elapsed);if(elapsed>budget)++misses;
            next+=period;if(Clock::now()>next+period)next=Clock::now();std::this_thread::sleep_until(next);
        }finished.store(true);
    });
    struct Join{std::atomic<bool>& stop;std::thread& thread;~Join(){stop.store(true);if(thread.joinable())thread.join();}}join{stop,audio};
    struct Tick:Timer{std::function<void()> f;void timerCallback()override{f();}}timer;
    std::unique_ptr<SkellierEditor> editor;int opens=0,closes=0;double maxOpen=0,maxClose=0;bool frameOK=true;StringArray errors;
    auto snap=[&](const char* name){auto image=editor->createComponentSnapshot(editor->getLocalBounds(),true,1.f);FileOutputStream stream(out.getChildFile(name));return image.isValid()&&stream.openedOk()&&PNGImageFormat().writeImageToStream(image,stream);};
    auto close=[&]{if(editor){auto t=Clock::now();editor.reset();maxClose=std::max(maxClose,std::chrono::duration<double,std::milli>(Clock::now()-t).count());++closes;}};
    timer.f=[&]{try{
        if(finished.load()){close();MessageManager::getInstance()->stopDispatchLoop();return;}
        if(editor){if(opens==1)frameOK=snap("live-start.png")&&frameOK;else if(opens==2)frameOK=snap("live-end.png")&&frameOK;close();}
        else{auto t=Clock::now();editor=std::make_unique<SkellierEditor>(*processors[0]);maxOpen=std::max(maxOpen,std::chrono::duration<double,std::milli>(Clock::now()-t).count());++opens;}
    }catch(const std::exception& e){errors.add(e.what());stop.store(true);MessageManager::getInstance()->stopDispatchLoop();}};
    timer.startTimer(250);MessageManager::getInstance()->runDispatchLoop();timer.stopTimer();stop.store(true);audio.join();close();
    for(auto& p:processors)p->releaseResources();
    std::sort(durations.begin(),durations.end());auto pct=[&](double q){return durations.empty()?0.:durations[size_t(std::ceil(q*durations.size()))-1];};
    auto r=quick4::object();
    quick4::put(r,"mode","paced synthetic audio; non-real-time test thread; not DAW or hardware playback");
    quick4::put(r,"sample_rate",rate);quick4::put(r,"block_size",block);quick4::put(r,"instances",count);quick4::put(r,"planned_blocks",planned);quick4::put(r,"blocks",int(durations.size()));
    quick4::put(r,"budget_us",budget);quick4::put(r,"p95_us",pct(.95));quick4::put(r,"p99_us",pct(.99));quick4::put(r,"max_us",pct(1));quick4::put(r,"deadline_misses",misses);quick4::put(r,"late_wakeups",late);
    quick4::put(r,"nonfinite_samples",bad);quick4::put(r,"samples_above_full_scale",clips);quick4::put(r,"peak",peak);quick4::put(r,"editor_opens",opens);quick4::put(r,"editor_closes",closes);quick4::put(r,"max_open_ms",maxOpen);quick4::put(r,"max_close_ms",maxClose);quick4::put(r,"errors",quick4::strings(errors));
    bool passed=errors.isEmpty()&&frameOK&&out.getChildFile("live-start.png").existsAsFile()&&out.getChildFile("live-end.png").existsAsFile()&&int(durations.size())==planned&&bad==0&&misses==0&&opens==closes&&opens>=2;
    quick4::put(r,"passed",passed);return quick4::writeReport(out.getChildFile("stress.json"),r)&&passed?0:1;
}
