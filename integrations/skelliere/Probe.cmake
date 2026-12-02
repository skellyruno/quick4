# Pass as -DCMAKE_PROJECT_INCLUDE=/absolute/Quick4/integrations/skelliere/Probe.cmake
# Test-only target; no shipping target mutation.
if(CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_SOURCE_DIR AND PROJECT_NAME STREQUAL "SkellierRack")
  function(quick4_add_skelliere_probe)
    if(NOT TARGET SkellierRack)
      message(FATAL_ERROR "Skelliere target not found")
    endif()
    add_executable(Quick4SkelliereProbe "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/NativeProbe.cpp")
    target_include_directories(Quick4SkelliereProbe PRIVATE
      "${CMAKE_SOURCE_DIR}/Source" "${CMAKE_BINARY_DIR}/SkellierRack_artefacts/JuceLibraryCode"
      "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../../include")
    target_link_libraries(Quick4SkelliereProbe PRIVATE SkellierRack SkellCore::UIRenderer SkellCore::DSP juce::juce_audio_utils juce::juce_gui_extra)
    target_compile_definitions(Quick4SkelliereProbe PRIVATE JUCE_WEB_BROWSER=0 JUCE_USE_CURL=0 SKELLIERE_SHARED_FLANG=1)
    target_compile_features(Quick4SkelliereProbe PRIVATE cxx_std_17)
  endfunction()
  cmake_language(DEFER CALL quick4_add_skelliere_probe)
endif()
