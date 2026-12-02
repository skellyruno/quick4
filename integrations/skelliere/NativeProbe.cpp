// Test-only adapter, linked against the selected Skelliere processor/editor.
#include "PluginProcessor.h"
#include "PluginEditor.h"
#include <quick4/Quality.h>
#include <cstdio>
#include <memory>
#include "Stress.h"
#include <quick4/AudioAB.h>
using namespace juce;
static void walk(Component& c,const std::function<void(Component&)>& f){f(c);for(int i=0;i<c.getNumChildComponents();++i)walk(*c.getChildComponent(i),f);}
static var bounds(Component& c){return quick4::rect(c.getScreenBounds());}
static var snapshot(SkellierProcessor& p){
    auto result=quick4::object(); StringArray errors; auto values=quick4::object();
    for(const auto& [id,v]:quick4::parameterValues(p,errors))values.getDynamicObject()->setProperty(id,v);
    quick4::put(result,"parameters",values); quick4::put(result,"errors",quick4::strings(errors));
    quick4::put(result,"passed",errors.isEmpty()); quick4::put(result,"factory",p.matchingFactoryPreset());
    quick4::put(result,"scale",p.editorScale.load()); quick4::put(result,"tune_flats",p.tuneFlats.load());
    Array<var> types,enabled,art;for(int i=0;i<skl::kNumSlots;++i){types.add(p.slotType(i));enabled.add(p.slotOn(i));art.add(p.artworkChoices[size_t(i)].load());}
    quick4::put(result,"types",var(types));quick4::put(result,"enabled",var(enabled));quick4::put(result,"artwork",var(art));return result;
}
struct Window final : DocumentWindow {Window():DocumentWindow("Quick4 Skelliere native input",Colours::black,DocumentWindow::closeButton){} void closeButtonPressed()override{MessageManager::getInstance()->stopDispatchLoop();}};
struct Poll final : Timer {std::function<void()> f;void timerCallback()override{f();}};
int main(int argc,char** argv){
    if(argc<3)return 2; ScopedJuceInitialiser_GUI gui; const String mode(argv[1]); const File out(String::fromUTF8(argv[2]));
    if(!out.isDirectory())return 2;
    if(mode=="stress")return (argc>=7&&argc<=9)?stressRun(out,String(argv[3]).getIntValue(),String(argv[4]).getIntValue(),String(argv[5]).getIntValue(),String(argv[6]).getIntValue(),argc>=8?String(argv[7]):String("cycle"),argc==9?String(argv[8]):String("full")):2;
    auto p=std::make_unique<SkellierProcessor>();
    if(mode=="audio"){if(argc!=7)return 2;int factory=String(argv[3]).getIntValue();if(factory<0||factory>=SkellierProcessor::numFactory())return 2;p->applyFactory(factory);return quick4::renderAB(*p,out,String(argv[4]).getIntValue(),String(argv[5]).getIntValue(),String(argv[6]).getIntValue());}
    p->prepareToPlay(48000.,512);
    if(mode=="export" || mode=="restore") {
        if(argc!=4)return 2;
        if(mode=="export"){
            int factory=String(argv[3]).getIntValue(); if(factory<0||factory>=SkellierProcessor::numFactory())return 2;
            p->applyFactory(factory);p->editorScale.store(.7f);p->tuneFlats.store(true);
            MemoryBlock block; p->getStateInformation(block); auto state=out.getChildFile("state.bin");
            if(state.exists()||block.getSize()==0||!state.replaceWithData(block.getData(),block.getSize()))return 1;
        }else{
            MemoryBlock block; if(!File(String::fromUTF8(argv[3])).loadFileAsData(block)||block.getSize()==0||block.getSize()>64*1024*1024)return 2;
            // Deliberately seed a different destination before restoring.
            p->applyFactory(6); p->editorScale.store(1.25f);p->tuneFlats.store(false);
            p->setStateInformation(block.getData(),int(block.getSize()));
        }
        auto state=snapshot(*p); bool ok=quick4::writeReport(out.getChildFile("native-state.json"),state) && bool(state.getProperty("passed",false));
        p->releaseResources();return ok?0:1;
    }
    if(mode!="pointer" || argc!=3)return 2;
    p->applyFactory(3);p->editorScale.store(1.f); SkellierEditor editor(*p); Window window;
    window.setUsingNativeTitleBar(true);window.setContentNonOwned(&editor,true);window.centreWithSize(editor.getWidth(),editor.getHeight());window.setVisible(true);window.toFront(true);
    ComboBox* menu=nullptr;walk(editor,[&](Component& c){if(auto* b=dynamic_cast<ComboBox*>(&c))if(b->getProperties().contains("rackPresetMenu"))menu=b;});
    if(!menu){window.clearContentComponent();return 3;}
    Poll poll;int ticks=0;bool done=false;poll.f=[&]{
        auto state=quick4::object(); quick4::put(state,"selector",bounds(*menu));quick4::put(state,"editor",bounds(editor));quick4::put(state,"selected",menu->getSelectedId());quick4::put(state,"factory",p->matchingFactoryPreset());quick4::put(state,"label",menu->getText());
        Array<var> pop;walk(editor,[&](Component& c){if(c.getName()=="menu"&&c.isVisible()){auto q=quick4::object();quick4::put(q,"bounds",bounds(c));quick4::put(q,"children",c.getNumChildComponents());pop.add(q);}});quick4::put(state,"popup",var(pop));
        if(!out.getChildFile("state.json").replaceWithText(JSON::toString(state))){MessageManager::getInstance()->stopDispatchLoop();return;}
        done=out.getChildFile("done").exists();if(done||++ticks>600)MessageManager::getInstance()->stopDispatchLoop();
    };poll.startTimer(100);MessageManager::getInstance()->runDispatchLoop();poll.stopTimer();window.clearContentComponent();p->releaseResources();return done?0:1;
}
