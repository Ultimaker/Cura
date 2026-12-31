# Protocol shared between Cura front-end and CuraEngine
The communication between the front-end and CuraEngine uses [libArcus](https://github.com/Ultimaker/libArcus) (`pyArcus` on the Python side), which exchanges Protobuf messages through a local socket.

The protocol is defined in the `Cura.proto` file. The very same file exists in both `Cura/plugins/CuraEngineBackend/Cura.proto` and `CuraEngine/Cura.proto`, thus when changing any of them, make sure you copy it to the other project.

* In the front-end, no protobuf class is generated: the `Cura.proto` file is loaded at runtime by `pyArcus`, which creates the messages dynamically from their type name (e.g. `cura.proto.Slice`). Thus there is nothing to re-generate or commit when the file changes.
* In CuraEngine, the C++ classes are generated automatically via CMake at build-time, so there is no need to care about re-generating either.

# Protocol description
Cura listens on a local port, and starts CuraEngine, which connects to it (`CuraEngine connect 127.0.0.1:<port>`). Both sides then exchange messages, each of them being identified by its type name.

Messages sent by the front-end to the engine, in this order:

1. `Slice`: the global settings, the extruders settings, the engine plugins and some metadata for the whole slice.
2. For each group of objects to print (several of them when printing one at a time):
    * `MeshGroup`: the settings of the group.
    * `Object`: one for each object of the group, with its mesh data and its settings.
3. `StartSlice`: all the data has been sent, the engine can start slicing.

The messages are sent one by one as soon as they are prepared, so that the engine can already process them while the front-end is still preparing the next ones.

Messages sent by the engine to the front-end: `Progress`, `LayerOptimized` (layer data for the layer view), `GCodeLayer` (a piece of g-code), `SliceUUID`, `PrintTimeMaterialEstimates`, `InitialExtruder`, and finally `SlicingFinished`.

The engine only slices once per run: after sending `SlicingFinished`, it closes the connection and exits, and the front-end starts a new engine for the next slice.
