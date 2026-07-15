# csyn_ros2_bridge

ROS 2 integration for **csyn**: Synapse FlatBuffers payloads carried over
Zenoh.

The repository is generator-first. `synapse_fbs` remains the only authored
protocol schema; ROS interfaces and bridge conversion code are derived from
the pinned schema release.

## Packages

- `csyn_msgs` generates ROS 2 IDL clones from every FlatBuffers struct, table,
  enum, and union in `synapse_fbs`.
- `csyn_ros2_bridge` is the Rust `rclrs`/Zenoh runtime, driven by generated
  conversions from the same type model.

Generated `.idl` files are build artifacts. They are written below
`build/csyn_msgs/generated/msg`, consumed by `rosidl_generate_interfaces()`,
and installed by ROS tooling, but are never committed to this repository.

The `synapse_fbs` submodule is pinned to the current `0.8.0` schema used by
the Rust runtime dependency. Updating the wire schema is one deliberate
submodule change; the next build regenerates the complete ROS interface set.

## Build

Nix provides the supported development and CI environment, including ROS 2
Jazzy, Rust, the ROS Rust generator, and the required colcon plugins.

The flake uses `nix-ros-overlay` and its ROS-aware environment builder. The
Rust colcon/ament extensions are pinned in the flake, so no system ROS or
Python packages are required.

```sh
git clone --recurse-submodules \
  https://github.com/CogniPilot/csyn_ros2_bridge.git
cd csyn_ros2_bridge
nix develop
colcon build
```

Run the complete build and test sequence used by GitHub Actions with:

```sh
nix run .#ci
```

For local schema development, generate its Rust package, then point both
schema generation and Cargo at that checkout:

```sh
cd "$HOME/git/synapse_fbs"
nix develop --command \
  cargo run --locked --manifest-path xtask/Cargo.toml -- build --release-name local

cd "$HOME/git/csyn_ros2_bridge"
CSYN_SYNAPSE_FBS_DIR="$HOME/git/synapse_fbs/fbs" nix develop --command \
  colcon build --base-paths csyn_msgs csyn_ros2_bridge \
    --packages-up-to csyn_ros2_bridge \
    --cargo-args " --config" \
      "paths=['$HOME/git/synapse_fbs/target/xtask/packages/rust']"
```

After building, generated interfaces are normal ROS messages:

```py
from csyn_msgs.msg import ExternalOdometryData, Severity

message = ExternalOdometryData()
severity = Severity.INFORMATIONAL
```

## Schema mapping

| FlatBuffers | ROS 2 IDL |
| --- | --- |
| scalar | exact-width IDL scalar |
| `struct` / `table` | ROS message struct |
| nested object | generated `csyn_msgs::msg` member |
| vector | IDL sequence |
| fixed array | IDL fixed array |
| enum | exact-width value plus generated constants |
| union | discriminator plus byte sequence carrier |

ROS CDR is intentionally not treated as csyn wire encoding. The bridge must
perform generated field conversion: fixed-layout csyn topics use their bare
FlatBuffers struct bytes, while variable topics use FlatBuffers root tables.

The runtime is Rust throughout: `rclrs` for ROS 2, the native `zenoh` crate,
and the published `synapse_fbs` crate. `rosidl_generator_rs` turns the
build-tree IDL into the `csyn_msgs` Rust crate consumed by the bridge.

The first end-to-end bridge path subscribes to csyn `vehicle_health` samples
and publishes `csyn_msgs/msg/VehicleHealth` on `/csyn/vehicle_health`.
`CSYN_CONNECT` selects the Zenoh router (default `tcp/127.0.0.1:7447`) and
`CSYN_ROS_PREFIX` changes the ROS topic prefix.

## Test

```sh
nix run .#ci
```

## License

Apache-2.0
