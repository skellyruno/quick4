// Independent test-only VST3 host. Loads one explicitly supplied binary bundle.
#include <juce_audio_processors/juce_audio_processors.h>
#include <juce_gui_extra/juce_gui_extra.h>
#include <atomic>
#include <chrono>
#include <cmath>
#include <iostream>
#include <thread>
#include <vector>
#include <algorithm>
#include <stdexcept>
#include <set>
#if JUCE_LINUX
#include <time.h>
#endif
using namespace juce;
using Clock=std::chrono::steady_clock;
static void require(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
static void pump(int ms){MessageManager::getInstance()->runDispatchLoopUntil(ms);}
// Diagnostic only: thread CPU distinguishes executing from descheduled time.
// The strict wall-clock deadline gate remains unchanged.
static double threadCpuUs(){
#if JUCE_LINUX
    timespec t{};if(clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t)==0)return double(t.tv_sec)*1.e6+double(t.tv_nsec)*.001;
#endif
    return -1.;
}
struct Transport:AudioPlayHead{
    int rate; std::atomic<int64_t> frame{0};
    explicit Transport(int r):rate(r){}
    Optional<PositionInfo> getPosition() const override { PositionInfo p;const auto now=frame.load(std::memory_order_relaxed);p.setTimeInSamples(now);p.setTimeInSeconds(double(now)/rate);p.setBpm(120.);p.setPpqPosition(double(now)*2/rate);p.setIsPlaying(true);return p; }
};
struct HostWindow:DocumentWindow{
    explicit HostWindow(AudioProcessorEditor* e):DocumentWindow("Quick4 external VST3 editor",Colours::black,DocumentWindow::closeButton){setUsingNativeTitleBar(true);setContentOwned(e,true);centreWithSize(getWidth(),getHeight());setVisible(true);}
    void closeButtonPressed() override {setVisible(false);}
};
static void put(DynamicObject& o,const char* key,var v){o.setProperty(key,v);}
static void write(const File& f,var v){require(!f.exists(),"Report already exists");require(f.replaceWithText(JSON::toString(v,true)),"Cannot write report");}
struct Session{
    Transport playhead;
    std::unique_ptr<AudioPluginInstance> plugin;
    AudioBuffer<float> audio;
    MidiBuffer midi;
    Session(AudioPluginFormatManager& manager,const PluginDescription& desc,int rate,int block):playhead(rate){
        String error;plugin=manager.createPluginInstance(desc,rate,block,error);
        if(!plugin)throw std::runtime_error(error.toStdString());
        auto layout=plugin->getBusesLayout();
        require(layout.inputBuses.size()>0&&layout.outputBuses.size()>0,"Requires audio effect with main buses");
        for(int i=0;i<layout.inputBuses.size();++i)layout.inputBuses.set(i,i==0?AudioChannelSet::stereo():AudioChannelSet::disabled());
        for(int i=0;i<layout.outputBuses.size();++i)layout.outputBuses.set(i,i==0?AudioChannelSet::stereo():AudioChannelSet::disabled());
        require(plugin->setBusesLayout(layout),"Stereo main buses with aux disabled not supported");
        plugin->setPlayHead(&playhead);plugin->setRateAndBufferSizeDetails(rate,block);plugin->prepareToPlay(rate,block);
        audio.setSize(jmax(plugin->getTotalNumInputChannels(),plugin->getTotalNumOutputChannels()),block);midi.ensureSize(4096);
    }
    ~Session(){if(plugin){plugin->releaseResources();plugin->setPlayHead(nullptr);plugin.reset();}}
    double process(int block,int rate,double* cpu=nullptr){
        audio.clear();midi.clear();
        const auto frame=playhead.frame.load(std::memory_order_relaxed);
        for(int i=0;i<block;++i){double t=double(frame+i)/rate;float x=float(.14*std::sin(MathConstants<double>::twoPi*173*t)+.06*std::sin(MathConstants<double>::twoPi*4300*t));audio.setSample(0,i,x);audio.setSample(1,i,x*.8f);}
        const auto cpuStart=cpu?threadCpuUs():-1.;auto start=Clock::now();plugin->processBlock(audio,midi);auto us=std::chrono::duration<double,std::micro>(Clock::now()-start).count();if(cpu){const auto end=threadCpuUs();*cpu=cpuStart>=0&&end>=cpuStart?end-cpuStart:-1.;}playhead.frame.fetch_add(block,std::memory_order_relaxed);return us;
    }
};
int main(int argc,char** argv){
    if(argc!=8&&argc!=9){std::cerr<<"Usage: Quick4ExternalHost bundle output rate block seconds instances cycles [fixture.json]\n";return 2;}
    auto path=File(String::fromUTF8(argv[1])),out=File(String::fromUTF8(argv[2]));int rate=String(argv[3]).getIntValue(),block=String(argv[4]).getIntValue(),seconds=String(argv[5]).getIntValue(),instances=String(argv[6]).getIntValue(),cycles=String(argv[7]).getIntValue();
    if(!path.isDirectory()||!path.hasFileExtension("vst3")||!out.isDirectory()||out.getChildFile("host-native.json").exists()||rate<44100||rate>192000||block<32||block>2048||seconds<3||seconds>1800||instances<1||instances>4||cycles<1||cycles>100)return 2;
    ScopedJuceInitialiser_GUI gui;
    try{
        AudioPluginFormatManager manager;auto format=std::make_unique<VST3PluginFormat>();OwnedArray<PluginDescription> found;format->findAllTypesForFile(found,path.getFullPathName());require(found.size()==1,"Expected exactly one VST3 plugin class");auto desc=*found[0];require(!desc.isInstrument,"This test is for audio effects");manager.addFormat(std::move(format));
        std::vector<std::unique_ptr<Session>> sessions;
        for(int i=0;i<instances;++i)sessions.push_back(std::make_unique<Session>(manager,desc,rate,block));
        std::set<int> fixtureIndices;
        int fixtureWrites=0;
        if(argc==9){
            auto fixture=JSON::parse(File(String::fromUTF8(argv[8])));auto* rows=fixture.getArray();
            require(rows!=nullptr&&rows->size()>0,"Fixture must be a nonempty normalized parameter array");
            // Validate every identity/value against every instance before changing any state.
            for(const auto& row:*rows){
                auto* entry=row.getDynamicObject();require(entry&&entry->getProperties().size()==3,"Invalid fixture entry");
                auto index=entry->getProperty("index"),name=entry->getProperty("name"),value=entry->getProperty("value");
                require(index.isInt()&&name.isString()&&(value.isDouble()||value.isInt()),"Invalid fixture types");
                const int i=int(index);const double v=double(value);require(fixtureIndices.insert(i).second&&std::isfinite(v)&&v>=0&&v<=1,"Duplicate fixture index or invalid normalized value");
                for(auto& session:sessions){auto ps=session->plugin->getParameters();require(i>=0&&i<ps.size()&&ps[i]->getName(128)==name.toString(),"Fixture parameter identity mismatch");}
            }
            for(auto& session:sessions){auto ps=session->plugin->getParameters();for(const auto& row:*rows){auto* entry=row.getDynamicObject();ps[int(entry->getProperty("index"))]->setValueNotifyingHost(float(double(entry->getProperty("value"))));++fixtureWrites;}session->process(block,rate);}
            pump(100);
            for(auto& session:sessions){auto ps=session->plugin->getParameters();for(const auto& row:*rows){auto* entry=row.getDynamicObject();require(std::abs(double(ps[int(entry->getProperty("index"))]->getValue())-double(entry->getProperty("value")))<.0001,"Fixture write not acknowledged");}}
            std::cout<<"FIXTURE_APPLIED parameters="<<fixtureIndices.size()<<" writes="<<fixtureWrites<<std::endl;
        }
        auto& primary=*sessions[0]->plugin;require(primary.hasEditor(),"Plugin lacks native editor");
        auto parameters=primary.getParameters();int param=-1;float requested=0.f;
        for(int i=0;i<parameters.size();++i){auto* p=parameters[i];if(!fixtureIndices.count(i)&&p->isAutomatable()&&!p->isDiscrete()&&!p->isMetaParameter()){param=i;requested=p->getValue()>.5f?.25f:.75f;break;}}
        require(param>=0,"No continuous automatable parameter");parameters[param]->setValueNotifyingHost(requested);sessions[0]->process(block,rate);pump(100);
        float savedValue=parameters[param]->getValue();require(std::abs(savedValue-requested)<.005f,"Host parameter set not acknowledged");
        MemoryBlock state;primary.getStateInformation(state);require(state.getSize()>0&&state.getSize()<=64*1024*1024,"Invalid state bytes");
        struct ParamSnapshot {int index; String id,name; float value;};
        auto parameterId=[](AudioProcessorParameter* p){if(auto* hosted=dynamic_cast<HostedAudioProcessorParameter*>(p))return hosted->getParameterID();return String();};
        std::vector<ParamSnapshot> snapshot;
        for(int i=0;i<parameters.size();++i)if(parameters[i]->isAutomatable()&&!parameters[i]->isMetaParameter())snapshot.push_back({i,parameterId(parameters[i]),parameters[i]->getName(128),parameters[i]->getValue()});
        require(state.getSize()>0&&out.getChildFile("state.bin").create().wasOk(),"Could not create state fixture");
        require(out.getChildFile("state.bin").replaceWithData(state.getData(),state.getSize()),"Could not save state fixture");
        const int planned=(seconds*rate+block-1)/block;std::vector<double> timings;timings.reserve(size_t(planned));
        std::atomic<bool> done{false};std::atomic<int> bad{0},clips{0},misses{0};std::atomic<int> completed{0};std::atomic<bool> workerFailed{false};int lateWakes=0,reanchors=0;double sumSquares=0;int64_t samples=0;const double budget=double(block)*1e6/rate;
        auto period=std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(double(block)/rate));
        // Record only missed deadlines; reserve before the realtime loop.
        struct Miss{int block,phaseBegin,phaseEnd;double wallUs,cpuUs,largestInstanceUs;};
        std::vector<Miss> missDetails;missDetails.reserve(size_t(planned));
        std::atomic<int> editorPhase{0}; // idle=0, opening=1, visible=2, closing=3
        std::thread worker([&]{try{auto next=Clock::now();for(int n=0;n<planned;++n){if(Clock::now()>next+period)++lateWakes;const int phaseBegin=editorPhase.load(std::memory_order_relaxed);double elapsed=0,cpuTotal=0,largest=0;bool cpuValid=true;for(auto& s:sessions){double cpu=-1;const auto wall=s->process(block,rate,&cpu);elapsed+=wall;largest=std::max(largest,wall);if(cpu<0)cpuValid=false;else cpuTotal+=cpu;for(int c=0;c<2;++c)for(int i=0;i<block;++i){float v=s->audio.getSample(c,i);if(!std::isfinite(v))++bad;else{sumSquares+=double(v)*v;++samples;if(std::abs(v)>1)++clips;}}}timings.push_back(elapsed);if(elapsed>budget){++misses;missDetails.push_back({n,phaseBegin,editorPhase.load(std::memory_order_relaxed),elapsed,cpuValid?cpuTotal:-1.,largest});}++completed;next+=period;if(Clock::now()>next+period){next=Clock::now();++reanchors;}std::this_thread::sleep_until(next);}}catch(...){workerFailed=true;}done=true;});
        int opened=0,closed=0;double maxOpenMs=0,maxCloseMs=0;Array<var> lifecycle;std::string guiError;try{
            for(int i=0;i<cycles&&!done;++i){editorPhase.store(1,std::memory_order_relaxed);auto openStart=Clock::now();auto* e=primary.createEditorIfNeeded();require(e!=nullptr,"VST3 editor creation failed");{
                HostWindow window(e);pump(i==0?500:50);require(window.isShowing()&&e->isShowing(),"Hosted editor is not showing");++opened;editorPhase.store(2,std::memory_order_relaxed);double openMs=std::chrono::duration<double,std::milli>(Clock::now()-openStart).count();maxOpenMs=std::max(maxOpenMs,openMs);
                if(i==0){auto bounds=window.getScreenBounds();DynamicObject::Ptr marker=new DynamicObject();put(*marker,"x",bounds.getX());put(*marker,"y",bounds.getY());put(*marker,"width",bounds.getWidth());put(*marker,"height",bounds.getHeight());write(out.getChildFile("editor-visible.json"),var(marker.get()));pump(1200);}
                editorPhase.store(3,std::memory_order_relaxed);auto closeStart=Clock::now();window.clearContentComponent();++closed;double closeMs=std::chrono::duration<double,std::milli>(Clock::now()-closeStart).count();maxCloseMs=std::max(maxCloseMs,closeMs);DynamicObject::Ptr event=new DynamicObject();put(*event,"cycle",i+1);put(*event,"open_and_settle_ms",openMs);put(*event,"close_ms",closeMs);put(*event,"closed_during_playback",!done.load());lifecycle.add(var(event.get()));
            }editorPhase.store(0,std::memory_order_relaxed);pump(30);}
            while(!done)pump(30);
        }catch(const std::exception& e){guiError=e.what();}
        worker.join();require(guiError.empty(),guiError.c_str());require(!workerFailed,"Audio worker failed");
        // Restore state into a distinct loaded VST3 instance after unloading all prior instances.
        auto unloadStart=Clock::now();sessions.clear();double unloadMs=std::chrono::duration<double,std::milli>(Clock::now()-unloadStart).count();pump(100);
        Session reopened(manager,desc,rate,block);require(param<reopened.plugin->getParameters().size(),"Parameter index lost");auto* restored=reopened.plugin->getParameters()[param];restored->setValueNotifyingHost(savedValue<.5f?.9f:.1f);reopened.process(block,rate);pump(40);
        MemoryBlock persisted;require(out.getChildFile("state.bin").loadFileAsData(persisted)&&persisted==state,"Persisted fixture differs from saved state");
        reopened.plugin->setStateInformation(persisted.getData(),int(persisted.getSize()));reopened.process(block,rate);pump(100);
        double recall=std::abs(double(restored->getValue())-savedValue);double maxRecall=0;int checked=0,recallFailures=0;
        auto recalled=reopened.plugin->getParameters();Array<var> mismatches;
        for(const auto& item:snapshot){
            const bool identity=item.index<recalled.size()&&recalled[item.index]->getName(128)==item.name&&parameterId(recalled[item.index])==item.id;
            double value=identity?recalled[item.index]->getValue():0.;double error=identity?std::abs(value-item.value):1.;
            if(identity)++checked;if(std::isfinite(error))maxRecall=std::max(maxRecall,error);
            if(!identity||!std::isfinite(error)||error>=.005){++recallFailures;if(mismatches.size()<64){DynamicObject::Ptr m=new DynamicObject();put(*m,"index",item.index);put(*m,"id",item.id);put(*m,"name",item.name);put(*m,"identity_matches",identity);put(*m,"saved",item.value);put(*m,"restored",std::isfinite(value)?var(value):var());mismatches.add(var(m.get()));}}
        }
        int latency=reopened.plugin->getLatencySamples();
        std::sort(timings.begin(),timings.end());auto pct=[&](double q){return timings.empty()?0.:timings[size_t(std::ceil(q*timings.size()))-1];};
        DynamicObject::Ptr report=new DynamicObject();put(*report,"host","Quick4 independent JUCE VST3 host");put(*report,"plugin",desc.name);put(*report,"version",desc.version);put(*report,"sample_rate",rate);put(*report,"block_size",block);put(*report,"instances",instances);put(*report,"planned_blocks",planned);put(*report,"blocks",completed.load());put(*report,"editor_opens",opened);put(*report,"editor_closes",closed);put(*report,"requested_cycles",cycles);put(*report,"deadline_misses",misses.load());put(*report,"nonfinite_samples",bad.load());put(*report,"samples_above_full_scale",clips.load());put(*report,"p95_us",pct(.95));put(*report,"p99_us",pct(.99));put(*report,"max_us",pct(1));put(*report,"callback_budget_us",budget);put(*report,"rms",samples?std::sqrt(sumSquares/double(samples)):0.);put(*report,"state_bytes",int(state.getSize()));put(*report,"parameter",restored->getName(128));put(*report,"saved_value",savedValue);put(*report,"restored_value",restored->getValue());put(*report,"recall_error",recall);put(*report,"reported_latency_samples",latency);put(*report,"state_parameters_checked",checked);put(*report,"state_parameters_expected",int(snapshot.size()));put(*report,"state_parameter_failures",recallFailures);put(*report,"state_mismatches",var(mismatches));put(*report,"max_state_parameter_error",maxRecall);put(*report,"lifecycle",var(lifecycle));put(*report,"max_editor_open_and_settle_ms",maxOpenMs);put(*report,"max_editor_close_ms",maxCloseMs);put(*report,"unload_instances_ms",unloadMs);put(*report,"late_wakeups",lateWakes);put(*report,"schedule_reanchors",reanchors);put(*report,"fixture_parameters",int(fixtureIndices.size()));put(*report,"fixture_writes",fixtureWrites);put(*report,"physical_audio_device",false);put(*report,"fl_studio_verified",false);
        Array<var> missesJson;
        for(const auto& m:missDetails){DynamicObject::Ptr item=new DynamicObject();put(*item,"block_index",m.block);put(*item,"editor_phase_begin",m.phaseBegin);put(*item,"editor_phase_end",m.phaseEnd);put(*item,"wall_us",m.wallUs);put(*item,"thread_cpu_us",m.cpuUs>=0?var(m.cpuUs):var());put(*item,"largest_instance_wall_us",m.largestInstanceUs);missesJson.add(var(item.get()));}
        put(*report,"deadline_miss_details",var(missesJson));put(*report,"editor_phase_legend","0 idle, 1 opening, 2 visible, 3 closing");put(*report,"thread_cpu_clock_available",threadCpuUs()>=0);
        bool passed=completed==planned&&opened==cycles&&closed==cycles&&bad==0&&clips==0&&misses==0&&recall<.005&&recallFailures==0&&checked==int(snapshot.size())&&samples>0&&sumSquares>0;
        put(*report,"passed",passed);write(out.getChildFile("host-native.json"),var(report.get()));std::cout<<JSON::toString(var(report.get()))<<std::endl;return passed?0:1;
    }catch(const std::exception& e){std::cerr<<"Host failure: "<<e.what()<<std::endl;return 1;}
}
