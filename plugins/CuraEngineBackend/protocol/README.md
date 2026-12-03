# gRPC Protocol shared between Cura front-end and CuraEngine
The protocol is defined in the `Cura.proto` file. The very same files exists in both `Cura/plugins/CuraEngineBackend/protocol/Cura.proto` and `CuraEngine/Cura.proto`, thus when changing any of them, make sure you copy it on the other project.

* In the frontend, the generated protobuf classes are stored in Git for development convenience. Thus every time the `Cura.proto` files changes, it is the responsibility of the developer to re-generate and commit them. In order to do that, a convenience script is provided, but requires the run venv to be setup:

```
source build/generators/virtual_python_env.sh
python ./scripts/update_protobuf_objects.py
```

* On CuraEngine, this is done automatically via CMake at build-time. Thus there is no need to care about re-generating.

# Protocol description
gRPC is designed to send unitary requests between remote objects, opening a new HTTP request for each call. This is too heavy in our case, so the workaround is to declare the following unique service:

```
service CuraEngineCommunication {
  rpc Communicate(stream CuraEngineMessage) returns (stream CuraClientMessage);
}
```

Because the arguments are declared with the `stream` flag, calling this method once will create a long-life communication channel, on which multiple messages can be exchanged in both directions.

# Fine-tuning the transport
In order to compare the performance of different transport settings (e.g. between platforms) without rebuilding anything, the following environment variables can be defined **before starting Cura**. They are all optional: when one is not defined, the default value is used. All values are non-negative integers, invalid ones are ignored with a warning. The engine is started with the environment of Cura, so the same variables apply on both sides of the communication. Every variable that is taken into account is logged at startup (`Using <variable> = <value>`).

| Variable | Applies to | Description |
|---|---|---|
| `CURA_GRPC_MAX_MESSAGE_SIZE` | both | Maximum size of a message, in bytes (default: 500 MiB) |
| `CURA_GRPC_HTTP2_LOOKAHEAD_BYTES` | both | `grpc.http2.lookahead_bytes`: HTTP/2 flow-control window of a stream |
| `CURA_GRPC_HTTP2_BDP_PROBE` | both | `grpc.http2.bdp_probe`: `0` or `1`, dynamic adjustment of the flow-control window |
| `CURA_GRPC_HTTP2_WRITE_BUFFER_SIZE` | both | `grpc.http2.write_buffer_size`: amount of data written at once |
| `CURA_GRPC_HTTP2_MAX_FRAME_SIZE` | both | `grpc.http2.max_frame_size`: maximum size of an HTTP/2 frame |
| `CURA_GRPC_TCP_READ_CHUNK_SIZE` | both | `grpc.experimental.tcp_read_chunk_size`: initial size of the chunks read from the socket |
| `CURA_GRPC_TCP_MIN_READ_CHUNK_SIZE` | both | `grpc.experimental.tcp_min_read_chunk_size` |
| `CURA_GRPC_TCP_MAX_READ_CHUNK_SIZE` | both | `grpc.experimental.tcp_max_read_chunk_size` |
| `CURA_GRPC_TCP_RECEIVE_BUFFER_SIZE` | both | `grpc.tcp_receive_buffer_size`: size of the socket receive buffer |
| `CURA_GRPC_MINIMAL_STACK` | both | `grpc.minimal_stack`: `0` or `1`, use a minimal set of channel filters |
| `CURA_GRPC_SO_REUSEPORT` | Cura (server) | `grpc.so_reuseport`: `0` or `1` |
| `CURA_GRPC_SERVER_MAX_WORKERS` | Cura (server) | Number of threads of the gRPC server (default: 4) |
| `CURA_GRPC_SEND_QUEUE_SIZE` | CuraEngine | Number of messages that can wait to be sent to Cura before the sender is blocked (default: 8) |
| `CURA_GRPC_RECEIVE_QUEUE_SIZE` | CuraEngine | Number of received messages that can wait to be processed before the reception is blocked (default: 2) |

The list of the channel-argument variables is defined in `Uranium/UM/Backend/GrpcBackendServer.py` for Cura and in `CuraEngine/src/communication/grpc/GrpcEnvironment.cpp` for the engine, they have to be kept in sync.
