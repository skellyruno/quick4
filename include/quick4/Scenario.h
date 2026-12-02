#pragma once
// Original Quick4 test helpers; called only from the local JUCE message thread.
// Never link these into a shipping audio callback.
#include <juce_audio_processors/juce_audio_processors.h>
#include <cmath>
#include <functional>
#include <memory>
#include <vector>

namespace quick4 {
struct AudioProbe {
    int blocks = 24;
    int blockSize = 512;
    double sampleRate = 48000.0;
    float amplitude = 0.25f;
};
inline juce::StringArray driveAudio(juce::AudioProcessor& p, const AudioProbe& cfg = {}) {
    juce::StringArray errors;
    if (cfg.blocks < 1 || cfg.blocks > 4096 || cfg.blockSize < 1 || cfg.blockSize > 16384
        || !std::isfinite(cfg.sampleRate) || cfg.sampleRate < 8000.0 || cfg.sampleRate > 384000.0
        || !std::isfinite(cfg.amplitude) || cfg.amplitude < 0.f || cfg.amplitude > 1.f) {
        errors.add("Invalid audio probe configuration"); return errors;
    }
    const auto channels = juce::jmax(p.getTotalNumInputChannels(), p.getTotalNumOutputChannels());
    if (channels < 1 || channels > 64) { errors.add("Unsupported probe channel layout"); return errors; }
    // Caller owns prepareToPlay/releaseResources and must use this same sample rate/block size.
    juce::AudioBuffer<float> buffer(channels, cfg.blockSize);
    juce::MidiBuffer midi;
    double phase = 0.0;
    const auto step = 6.283185307179586 * 173.0 / cfg.sampleRate;
    for (int b = 0; b < cfg.blocks; ++b) {
        buffer.clear(); midi.clear();
        for (int i = 0; i < cfg.blockSize; ++i) {
            const auto sample = cfg.amplitude * static_cast<float>(std::sin(phase));
            phase += step;
            if (phase >= 6.283185307179586) phase -= 6.283185307179586;
            for (int c = 0; c < p.getTotalNumInputChannels(); ++c) buffer.setSample(c, i, sample);
        }
        p.processBlock(buffer, midi);
        for (int c = 0; c < p.getTotalNumOutputChannels(); ++c)
            for (int i = 0; i < cfg.blockSize; ++i)
                if (!std::isfinite(buffer.getSample(c, i))) {
                    errors.add("Nonfinite audio at block " + juce::String(b)); return errors;
                }
    }
    return errors;
}
struct Step {
    juce::String id;
    std::function<void()> act;
    std::function<juce::StringArray()> inspect;
};
inline juce::StringArray runSteps(const std::vector<Step>& steps) {
    juce::StringArray errors;
    for (const auto& step : steps) {
        if (step.id.isEmpty() || !step.act || !step.inspect) {
            errors.add("Interaction requires name, action and assertion"); continue;
        }
        step.act();
        for (const auto& error : step.inspect()) errors.add(step.id + ": " + error);
    }
    return errors;
}
namespace detail {
template <class Processor>
auto createActiveEditor(Processor& processor, int) -> decltype(processor.createEditorAndMakeActive()) {
    return processor.createEditorAndMakeActive();
}
template <class Processor>
auto createActiveEditor(Processor& processor, long) -> decltype(processor.createEditorIfNeeded()) {
    return processor.createEditorIfNeeded();
}
} // namespace detail
inline juce::StringArray cycleEditors(juce::AudioProcessor& processor, int cycles,
    const std::function<juce::StringArray(juce::AudioProcessorEditor&)>& inspect) {
    juce::StringArray errors;
    if (cycles < 1 || cycles > 1000 || !inspect) { errors.add("Invalid lifecycle probe"); return errors; }
    // No existing editor may be alive; caller must supply prepared processor.
    if (processor.getActiveEditor() != nullptr) { errors.add("Close current editor before cycling"); return errors; }
    for (int i = 0; i < cycles; ++i) {
        const auto destroy = [&processor](juce::AudioProcessorEditor* editor) {
            if (editor != nullptr) {
                processor.editorBeingDeleted(editor);
                delete editor;
            }
        };
        std::unique_ptr<juce::AudioProcessorEditor, decltype(destroy)> editor(
            detail::createActiveEditor(processor, 0), destroy);
        if (!editor) { errors.add("Editor creation failed"); break; }
        for (const auto& error : inspect(*editor))
            errors.add("Cycle " + juce::String(i) + ": " + error);
        editor.reset();
        if (processor.getActiveEditor() != nullptr) { errors.add("Editor still registered after destruction"); break; }
    }
    return errors;
}
} // namespace quick4
