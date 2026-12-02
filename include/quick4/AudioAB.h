#pragma once
// Test-only deterministic two-channel audio regression adapter. Never in shipping DSP.
#include <juce_audio_processors/juce_audio_processors.h>
#include <cmath>
#include <cstdint>
#include "Quality.h"

namespace quick4 {
inline int renderAB(juce::AudioProcessor& p,const juce::File& folder,int rate,int block,int seconds) {
    using namespace juce;
    if(rate<44100||rate>192000||block<32||block>2048||seconds<1||seconds>10||
       p.getTotalNumInputChannels()!=2||p.getTotalNumOutputChannels()!=2)return 2;
    auto input=folder.getChildFile("input.f32"),output=folder.getChildFile("output.f32"),meta=folder.getChildFile("audio.json");
    if(input.exists()||output.exists()||meta.exists())return 2;
    FileOutputStream dry(input),wet(output);
    if(!dry.openedOk()||!wet.openedOk())return 2;
    // Same exact signal, duration and block boundaries for every revision.
    int frames=((seconds*rate+block-1)/block)*block, bad=0,clips=0;
    AudioBuffer<float> buffer(2,block); MidiBuffer midi;
    p.prepareToPlay(rate,block);
    const int latency=p.getLatencySamples();
    uint32_t rng=0x12345678u;
    for(int at=0;at<frames;at+=block) {
        for(int i=0;i<block;++i) {
            const double t=double(at+i)/rate;
            const double phase=6.283185307179586;
            rng=1664525u*rng+1013904223u;
            const double noise=(double(rng>>8)/16777216.0-.5);
            const double env=t<.02?t/.02:t>seconds-.25?0.:.45+.55*std::pow(std::sin(phase*2.3*t),2);
            const double x=env*(.12*std::sin(phase*173*t)+.06*std::sin(phase*347*t)+.035*std::sin(phase*2100*t)+.018*noise);
            const double y=.84*x+env*.018*std::sin(phase*430*t);
            buffer.setSample(0,i,float(x));buffer.setSample(1,i,float(y));
            if(!dry.writeFloat(float(x))||!dry.writeFloat(float(y))){p.releaseResources();return 1;}
        }
        midi.clear();p.processBlock(buffer,midi);
        for(int i=0;i<block;++i)for(int c=0;c<2;++c) {
            auto v=buffer.getSample(c,i);
            if(!std::isfinite(v))++bad;else if(std::abs(v)>1.f)++clips;
            if(!wet.writeFloat(v)){p.releaseResources();return 1;}
        }
    }
    const int endLatency=p.getLatencySamples();p.releaseResources();dry.flush();wet.flush();
    auto report=object();put(report,"sample_rate",rate);put(report,"block_size",block);put(report,"frames",frames);put(report,"channels",2);
    put(report,"stimulus","quick4-original-multitone-noise-v1");put(report,"format","f32le-interleaved");
    put(report,"latency_samples",latency);put(report,"end_latency_samples",endLatency);put(report,"nonfinite_samples",bad);put(report,"samples_above_full_scale",clips);
    put(report,"passed",bad==0&&latency==endLatency&&dry.getStatus().wasOk()&&wet.getStatus().wasOk());
    return writeReport(meta,report)&&bool(report.getProperty("passed",false))?0:1;
}
}
