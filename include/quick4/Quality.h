#pragma once
// Quick4 native quality checks. Test executables only; GUI/message thread.
#include "Scenario.h"
#include <juce_gui_basics/juce_gui_basics.h>
#include <algorithm>
#include <chrono>
#include <limits>
#include <map>
#include <set>
#include <stdexcept>

namespace quick4 {
inline juce::var object() { return juce::var(new juce::DynamicObject()); }
inline void put(juce::var& o, const char* k, const juce::var& v) { o.getDynamicObject()->setProperty(k,v); }
inline juce::var strings(const juce::StringArray& s) {
    juce::Array<juce::var> a; for (const auto& v : s) a.add(v); return juce::var(a);
}
inline juce::var rect(juce::Rectangle<int> r) {
    juce::Array<juce::var> a; a.add(r.getX()); a.add(r.getY()); a.add(r.getWidth()); a.add(r.getHeight()); return juce::var(a);
}
struct Target {
    juce::String id;
    juce::Component::SafePointer<juce::Component> component;
    bool allowClipped = false; // Explicitly scrollable or intentionally clipped controls only.
    bool painted = false;
    juce::Rectangle<int> localArea;
    Target(juce::String name, juce::Component& c, bool clipped = false)
        : id(std::move(name)), component(&c), allowClipped(clipped) {}
    // A named region drawn by an actual owner component, in its local coordinates.
    Target(juce::String name, juce::Component& owner, juce::Rectangle<int> region, bool clipped = false)
        : id(std::move(name)), component(&owner), allowClipped(clipped), painted(true), localArea(region) {}
};
struct LayoutPair { juce::String first, second; };
inline juce::var inspectLayout(juce::Component& root, const std::vector<Target>& targets,
                              const std::vector<LayoutPair>& nonOverlapping = {}) {
    auto report = object(); juce::Array<juce::var> rows, issues, assertions;
    struct Bounds { juce::Rectangle<int> full, visible; bool shown; };
    std::map<juce::String, Bounds> bounds;
    const auto issue = [&](const char* kind, const juce::String& id, const juce::String& detail,
                           juce::Rectangle<int> area = {}) {
        auto row = object(); put(row,"kind",kind); put(row,"id",id); put(row,"detail",detail);
        put(row,"rect",rect(area)); issues.add(row);
    };
    for (const auto& t : targets) {
        auto* c = t.component.getComponent();
        if (t.id.isEmpty() || bounds.count(t.id) || !c || (c != &root && !root.isParentOf(c))) {
            issue("invalid-target", t.id, "Missing, duplicate or detached target"); continue;
        }
        auto full = root.getLocalArea(c,t.painted?t.localArea:c->getLocalBounds());
        auto visible = full.getIntersection(root.getLocalBounds());
        bool shown = true;
        for (auto* node = c; node != nullptr && node != &root; node = node->getParentComponent()) {
            shown = shown && node->isVisible();
            visible = visible.getIntersection(root.getLocalArea(node,node->getLocalBounds()));
        }
        bounds.emplace(t.id, Bounds{full,visible,shown});
        auto row = object(); put(row,"id",t.id); put(row,"bounds",rect(full)); put(row,"visible_bounds",rect(visible));
        put(row,"visible",shown); put(row,"painted_region",t.painted); put(row,"allow_clipped",t.allowClipped); rows.add(row);
        if (shown && (full.isEmpty() || (!t.allowClipped && visible != full)))
            issue("clipping",t.id,"Control is zero-size or extends beyond visible ancestor bounds",full);
    }
    for (const auto& pair : nonOverlapping) {
        juce::Array<juce::var> ids; ids.add(pair.first); ids.add(pair.second); assertions.add(juce::var(ids));
        auto a = bounds.find(pair.first), b = bounds.find(pair.second);
        if (pair.first == pair.second || a == bounds.end() || b == bounds.end()) {
            issue("invalid-pair",pair.first+" / "+pair.second,"Unresolved overlap assertion"); continue;
        }
        if (a->second.shown && b->second.shown) {
            auto overlap = a->second.visible.getIntersection(b->second.visible);
            if (!overlap.isEmpty()) issue("overlap",pair.first+" / "+pair.second,"Declared disjoint controls intersect",overlap);
        }
    }
    put(report,"targets",juce::var(rows)); put(report,"overlap_assertions",juce::var(assertions)); put(report,"issues",juce::var(issues));
    put(report,"passed",issues.isEmpty()); return report;
}
// Exercise actual ComboBox notification path. This is semantic selection, not OS pointer navigation.
inline juce::StringArray selectCombo(juce::ComboBox& combo, int itemId,
    const std::function<void()>& settle, const std::function<juce::StringArray()>& inspect) {
    juce::StringArray errors;
    bool exists = false;
    for (int i=0;i<combo.getNumItems();++i) exists |= combo.getItemId(i)==itemId;
    if (!exists || !combo.isEnabled() || !combo.isVisible() || !settle || !inspect) {
        errors.add("Unavailable menu item, disabled control or missing assertion"); return errors;
    }
    combo.setSelectedId(itemId,juce::sendNotificationSync);
    settle();
    errors.addArray(inspect());
    return errors;
}
// Parameter identities and values are compared on distinct processors. The caller owns factory
// construction/prepare and may add checks for nonparameter state, e.g. rack ordering.
using ParameterMap = std::map<juce::String,float>;
inline ParameterMap parameterValues(juce::AudioProcessor& p, juce::StringArray& errors) {
    ParameterMap values;
    for (auto* param : p.getParameters()) {
        auto* identified = dynamic_cast<juce::AudioProcessorParameterWithID*>(param);
        if (!identified || identified->paramID.isEmpty() ||
            !std::isfinite(param->getValue()) ||
            !values.emplace(identified->paramID,param->getValue()).second)
            errors.add("Missing/duplicate parameter identity or invalid value");
    }
    return values;
}
inline juce::var presetRoundTrip(juce::AudioProcessor& source, juce::AudioProcessor& destination,
    const std::function<juce::StringArray()>& inspect = {}, float tolerance = 1.0e-5f) {
    auto report = object(); juce::StringArray errors;
    if (&source == &destination || !std::isfinite(tolerance) || tolerance < 0.f || tolerance > 0.01f) {
        errors.add("Requires distinct processors and a bounded finite tolerance");
        put(report,"passed",false); put(report,"errors",strings(errors)); return report;
    }
    auto before = parameterValues(source,errors);
    juce::MemoryBlock state; source.getStateInformation(state);
    if (state.getSize() == 0 || state.getSize() > static_cast<size_t>(std::numeric_limits<int>::max()))
        errors.add("Empty or oversized serialized state");
    else destination.setStateInformation(state.getData(),static_cast<int>(state.getSize()));
    auto after = parameterValues(destination,errors);
    if (before.size() != after.size()) errors.add("Parameter ID count changed");
    float maxError = 0.f;
    for (const auto& [id,value] : before) {
        const auto match = after.find(id);
        if (match == after.end()) { errors.add("Missing parameter: "+id); continue; }
        const auto delta = std::abs(value-match->second); maxError = std::max(maxError,delta);
        if (delta > tolerance) errors.add("Recall mismatch: "+id);
    }
    if (inspect) errors.addArray(inspect());
    put(report,"parameter_count",static_cast<int>(before.size())); put(report,"state_bytes",static_cast<juce::int64>(state.getSize()));
    put(report,"max_normalized_error",maxError); put(report,"errors",strings(errors)); put(report,"passed",errors.isEmpty());
    return report;
}
struct ProfileConfig { int blocks=256, warmup=32, blockSize=512; double sampleRate=48000.0; };
inline juce::var profile(const std::vector<juce::AudioProcessor*>& processors, ProfileConfig cfg = {}) {
    auto report=object(); juce::StringArray errors;
    const auto finish=[&] { put(report,"errors",strings(errors)); put(report,"passed",errors.isEmpty()); return report; };
    if (processors.empty() || processors.size()>32 || cfg.blocks<1 || cfg.blocks>10000 ||
        cfg.warmup<0 || cfg.warmup>10000 || cfg.blockSize<1 || cfg.blockSize>16384 ||
        !std::isfinite(cfg.sampleRate) || cfg.sampleRate<8000 || cfg.sampleRate>384000) {
        errors.add("Invalid profile configuration"); return finish();
    }
    std::set<juce::AudioProcessor*> seen;
    std::vector<juce::AudioBuffer<float>> buffers;
    juce::Array<juce::var> latency;
    for(auto* p:processors) {
        if (!p || !seen.insert(p).second || p->getTotalNumInputChannels()<1 ||
            p->getTotalNumOutputChannels()<1 ||
            std::max(p->getTotalNumInputChannels(),p->getTotalNumOutputChannels())>64 ||
            std::abs(p->getSampleRate()-cfg.sampleRate)>0.5 || p->getBlockSize()!=cfg.blockSize) {
            errors.add("Unprepared, duplicate or unsupported processor"); return finish();
        }
        buffers.emplace_back(std::max(p->getTotalNumInputChannels(),p->getTotalNumOutputChannels()),cfg.blockSize);
        latency.add(p->getLatencySamples());
    }
    std::vector<double> times; times.reserve(static_cast<size_t>(cfg.blocks));
    juce::MidiBuffer midi; const auto deadline=1e6*cfg.blockSize/cfg.sampleRate;
    double phase=0.0; float peak=0.f; int misses=0, clipped=0, nonfinite=0;
    for(int b=-cfg.warmup;b<cfg.blocks;++b) {
        for(auto& buf:buffers) buf.clear();
        for(int i=0;i<cfg.blockSize;++i) {
            const auto s=0.25f*static_cast<float>(std::sin(phase));
            phase += 6.283185307179586*173.0/cfg.sampleRate;
            if (phase>=6.283185307179586) phase-=6.283185307179586;
            for(size_t p=0;p<processors.size();++p)
                for(int c=0;c<processors[p]->getTotalNumInputChannels();++c) buffers[p].setSample(c,i,s);
        }
        double elapsed=0.;
        for(size_t i=0;i<processors.size();++i) {
            midi.clear();
            auto start=std::chrono::steady_clock::now();
            processors[i]->processBlock(buffers[i],midi);
            elapsed+=std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-start).count();
            if(b>=0) for(int c=0;c<processors[i]->getTotalNumOutputChannels();++c)
                for(int s=0;s<cfg.blockSize;++s) {
                    auto v=buffers[i].getSample(c,s);
                    if(!std::isfinite(v)) { ++nonfinite; continue; }
                    peak=std::max(peak,std::abs(v)); if(std::abs(v)>1.f) ++clipped;
                }
        }
        if(b>=0) { times.push_back(elapsed); if(elapsed>deadline) ++misses; }
    }
    std::sort(times.begin(),times.end());
    const auto percentile=[&](double q) { return times[static_cast<size_t>(std::ceil(q*times.size()))-1]; };
    if(nonfinite) errors.add("Nonfinite output");
    if(misses) errors.add("Offline callback budget exceeded");
    put(report,"mode","offline serial callback timing; not DAW CPU or scheduling validation");
    put(report,"sample_rate",cfg.sampleRate); put(report,"block_size",cfg.blockSize); put(report,"blocks",cfg.blocks);
    put(report,"instances",static_cast<int>(processors.size())); put(report,"budget_us",deadline);
    put(report,"p50_us",percentile(.50)); put(report,"p95_us",percentile(.95)); put(report,"p99_us",percentile(.99));
    put(report,"max_us",times.back()); put(report,"deadline_misses",misses); put(report,"nonfinite_samples",nonfinite);
    put(report,"samples_above_full_scale",clipped); put(report,"peak",peak); put(report,"reported_latency_samples",juce::var(latency));
    return finish();
}
// Caller controls real animation/timer settling. Each frame is a native editor snapshot.
inline juce::var captureSequence(juce::Component& editor, const juce::File& directory, int frames,
    const std::function<void(int)>& advance) {
    auto report=object(); juce::StringArray errors; juce::Array<juce::var> rows;
    bool created = false;
    if(frames<2 || frames>120 || !advance || editor.getLocalBounds().isEmpty() || directory.exists() || directory.createDirectory().failed()) {
        errors.add("Sequence requires 2–120 frames and a new output directory");
    } else {
        created = true;
        const auto start=std::chrono::steady_clock::now();
        for(int i=0;i<frames;++i) {
            advance(i);
            const auto ms=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
            const auto file=directory.getChildFile("frame-"+juce::String(i).paddedLeft('0',4)+".png");
            auto image=editor.createComponentSnapshot(editor.getLocalBounds(),true,1.f);
            juce::FileOutputStream stream(file);
            if(!image.isValid() || !stream.openedOk() || !juce::PNGImageFormat().writeImageToStream(image,stream)) {
                errors.add("Native frame capture failed: "+file.getFileName()); break;
            }
            stream.flush(); auto row=object(); put(row,"file",file.getFileName()); put(row,"elapsed_ms",ms);
            rows.add(row);
        }
    }
    put(report,"frames",juce::var(rows)); put(report,"errors",strings(errors)); put(report,"passed",errors.isEmpty() && rows.size()==frames);
    if(created && !directory.getChildFile("sequence.json").exists())
        if(!directory.getChildFile("sequence.json").replaceWithText(juce::JSON::toString(report,false))) {
            errors.add("Could not write sequence manifest"); put(report,"errors",strings(errors)); put(report,"passed",false);
        }
    return report;
}
inline bool writeReport(const juce::File& file, const juce::var& report) {
    return !file.exists() && file.replaceWithText(juce::JSON::toString(report,false));
}
} // namespace quick4
