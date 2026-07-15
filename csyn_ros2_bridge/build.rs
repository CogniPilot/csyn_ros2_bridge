use std::{env, path::PathBuf, process::Command};

fn main() {
    let manifest_dir = PathBuf::from(env::var_os("CARGO_MANIFEST_DIR").unwrap());
    let repository = manifest_dir.parent().unwrap();
    let schema_dir = env::var_os("CSYN_SYNAPSE_FBS_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(|| repository.join("third_party/synapse_fbs/fbs"));
    let generator = repository.join("csyn_msgs/cmake/generate_idl.py");
    let output_dir = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    let conversions = output_dir.join("conversions.rs");

    println!("cargo:rerun-if-env-changed=CSYN_SYNAPSE_FBS_DIR");
    println!("cargo:rerun-if-changed={}", generator.display());
    for entry in std::fs::read_dir(&schema_dir).unwrap() {
        let path = entry.unwrap().path();
        if path.extension().is_some_and(|extension| extension == "fbs") {
            println!("cargo:rerun-if-changed={}", path.display());
        }
    }

    let status = Command::new("python3")
        .arg(generator)
        .arg("--schema-dir")
        .arg(schema_dir)
        .arg("--output-dir")
        .arg(output_dir.join("idl"))
        .arg("--rust-conversions-out")
        .arg(&conversions)
        .status()
        .expect("failed to run the csyn schema generator");
    assert!(status.success(), "csyn schema generation failed");
}
