{
  description = "Generated ROS 2 bridge for csyn (Synapse FlatBuffers over Zenoh)";

  nixConfig = {
    extra-substituters = [ "https://ros.cachix.org" ];
    extra-trusted-public-keys = [
      "ros.cachix.org-1:dSyZxI8geDCJrwgvCOHDoAfOm5sV1wCPjBkKL+38Rvo="
    ];
  };

  inputs = {
    nix-ros-overlay.url = "github:lopsided98/nix-ros-overlay/master";
    nixpkgs.follows = "nix-ros-overlay/nixpkgs";
  };

  outputs =
    {
      self,
      nixpkgs,
      nix-ros-overlay,
    }:
    let
      supportedSystems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = nixpkgs.lib.genAttrs supportedSystems;
      mkPkgs =
        system:
        import nixpkgs {
          inherit system;
          overlays = [ nix-ros-overlay.overlays.default ];
        };
    in
    {
      formatter = forAllSystems (system: (mkPkgs system).nixfmt);

      packages = forAllSystems (
        system:
        let
          pkgs = mkPkgs system;
          python = pkgs.python3;
          ps = pkgs.python3Packages;

          mkColconPlugin =
            {
              pname,
              version,
              url,
              hash,
              dependencies,
            }:
            ps.buildPythonPackage {
              inherit pname version dependencies;
              pyproject = true;
              src = pkgs.fetchurl { inherit url hash; };
              build-system = [ ps.setuptools ];
              doCheck = false;
            };

          colconCmake = mkColconPlugin {
            pname = "colcon-cmake";
            version = "0.2.29";
            url = "https://files.pythonhosted.org/packages/source/c/colcon-cmake/colcon-cmake-0.2.29.tar.gz";
            hash = "sha256-8cChTiUw07c4+NBlnCfVnioKA9/vYB5hNpu1CD6/H2k=";
            dependencies = [
              ps.colcon-core
              ps.colcon-library-path
              ps.colcon-test-result
              ps.packaging
            ];
          };

          colconPkgConfig = mkColconPlugin {
            pname = "colcon-pkg-config";
            version = "0.1.0";
            url = "https://files.pythonhosted.org/packages/source/c/colcon-pkg-config/colcon-pkg-config-0.1.0.tar.gz";
            hash = "sha256-gfxG0DcVkDC6eyOXDFc6Mc6tMV88JBAQGjzshY7Gv6M=";
            dependencies = [ ps.colcon-core ];
          };

          colconCargo = mkColconPlugin {
            pname = "colcon-cargo";
            version = "0.2.0";
            url = "https://files.pythonhosted.org/packages/source/c/colcon-cargo/colcon_cargo-0.2.0.tar.gz";
            hash = "sha256-E66G45eqB0056PrS3V4+QpfMvYHVe3E3vQgtFkb8eKA=";
            dependencies = [
              ps.colcon-core
              ps.toml
            ];
          };

          colconRos = mkColconPlugin {
            pname = "colcon-ros";
            version = "0.5.0";
            url = "https://files.pythonhosted.org/packages/source/c/colcon-ros/colcon-ros-0.5.0.tar.gz";
            hash = "sha256-eafon2+mNvfk/USoi3hg+x2pnVHwunvPC5tiShpXg2U=";
            dependencies = [
              ps."catkin-pkg"
              colconCmake
              ps.colcon-core
              colconPkgConfig
              ps.colcon-python-setup-py
              ps.colcon-recursive-crawl
            ];
          };

          colconRosCargo =
            (mkColconPlugin {
              pname = "colcon-ros-cargo";
              version = "0.2.0";
              url = "https://files.pythonhosted.org/packages/source/c/colcon-ros-cargo/colcon_ros_cargo-0.2.0.tar.gz";
              hash = "sha256-70taCMJRPSq2CPvO5aqudsc8RN0l194vLbT1UZWXfU8=";
              dependencies = [
                ps.colcon-core
                ps.colcon-library-path
                colconCargo
                colconRos
                ps.toml
              ];
            }).overridePythonAttrs
              (_: {
                # cargo-ament-build is a Rust binary in nixpkgs, so it intentionally
                # has no Python distribution metadata for the runtime dependency check.
                pythonRemoveDeps = [ "cargo-ament-build" ];
              });

          colcon = python.withPackages (_: [
            ps.colcon-package-information
            ps.colcon-package-selection
            ps.colcon-test-result
            colconRosCargo
          ]);

          rosEnv =
            with pkgs.rosPackages.jazzy;
            buildEnv {
              underlay = true;
              paths = [
                ament-cmake
                ament-cmake-core.out
                ament-cmake-pytest
                python-cmake-module.out
                rosidl-default-generators
                rosidl-default-runtime
                rosidl-generator-rs
                example-interfaces
                rosgraph-msgs
                test-msgs
                rcl
                rcl-action
                rmw-cyclonedds-cpp
              ];
            };

          cargoAmentBuild = pkgs.rustPlatform.buildRustPackage {
            pname = "cargo-ament-build";
            version = "0.1.11";
            src = pkgs.fetchCrate {
              pname = "cargo-ament-build";
              version = "0.1.11";
              hash = "sha256-R6Gsq3n83f6IA1HedRilJFXeVsYceNH90PzUN3ylB0g=";
            };
            cargoHash = "sha256-S30DssQ1KnMbhj0BGWVeSs07fN778BbM8EiMrAtNjuY=";
            doCheck = false;
          };

          toolchain = [
            rosEnv
            colcon
            cargoAmentBuild
            pkgs.cargo
            pkgs.rustc
            pkgs.rustfmt
            pkgs.clippy
            pkgs.cmake
            pkgs.ninja
            pkgs.pkg-config
            pkgs.clang
            pkgs.git
          ];

          ci = pkgs.writeShellApplication {
            name = "csyn-ros2-ci";
            runtimeInputs = toolchain;
            text = ''
              export AMENT_PREFIX_PATH="${rosEnv}"
              export CMAKE_PREFIX_PATH="${rosEnv}"
              export LD_LIBRARY_PATH="${rosEnv}/lib"
              export PYTHONPATH="${rosEnv}/${python.sitePackages}"
              export ROS_DISTRO=jazzy
              export ROS_PACKAGE_PATH="${rosEnv}/share"
              export ROS_PYTHON_VERSION="${pkgs.lib.versions.major python.version}"
              export ROS_VERSION=2
              export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
              unset COLCON_PREFIX_PATH ROS_ETC_DIR ROS_ROOT

              python -m unittest discover -s csyn_msgs/test -v
              cargo fmt --check --manifest-path csyn_ros2_bridge/Cargo.toml
              cargo_args=()
              if [ -n "''${CSYN_SYNAPSE_FBS_RUST_DIR:-}" ]; then
                cargo_args=(
                  --cargo-args " --config"
                  "paths=['$CSYN_SYNAPSE_FBS_RUST_DIR']"
                )
              fi
              colcon build \
                --base-paths csyn_msgs csyn_ros2_bridge \
                --packages-up-to csyn_ros2_bridge \
                "''${cargo_args[@]}" \
                --event-handlers console_direct+
              colcon test \
                --base-paths csyn_msgs csyn_ros2_bridge \
                --packages-up-to csyn_ros2_bridge \
                --event-handlers console_direct+
              colcon test-result --verbose
            '';
          };
        in
        {
          inherit ci;
          default = ci;
          ros-env = rosEnv;
          dev-tools = pkgs.symlinkJoin {
            name = "csyn-ros2-dev-tools";
            paths = toolchain;
          };
        }
      );

      apps = forAllSystems (system: {
        ci = {
          type = "app";
          program = "${self.packages.${system}.ci}/bin/csyn-ros2-ci";
        };
        default = self.apps.${system}.ci;
      });

      checks = forAllSystems (system: {
        ci-runner = self.packages.${system}.ci;
      });

      devShells = forAllSystems (
        system:
        let
          pkgs = mkPkgs system;
          python = pkgs.python3;
          rosEnv = self.packages.${system}.ros-env;
        in
        {
          default = pkgs.mkShell {
            packages = [ self.packages.${system}.dev-tools ];
            shellHook = ''
              export AMENT_PREFIX_PATH="${rosEnv}"
              export CMAKE_PREFIX_PATH="${rosEnv}"
              export LD_LIBRARY_PATH="${rosEnv}/lib"
              export PYTHONPATH="${rosEnv}/${python.sitePackages}"
              export ROS_DISTRO=jazzy
              export ROS_PACKAGE_PATH="${rosEnv}/share"
              export ROS_PYTHON_VERSION="${pkgs.lib.versions.major python.version}"
              export ROS_VERSION=2
              export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
              unset COLCON_PREFIX_PATH ROS_ETC_DIR ROS_ROOT

              echo "csyn ROS 2 development shell"
              echo "  nix run .#ci  # run the same checks as GitHub Actions"
            '';
          };
        }
      );
    };
}
