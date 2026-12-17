use cora_adapter::{Input, Package, trainer};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{fs, io::Write, path::Path};
use tempfile::tempdir;
fn fixture() -> Package {
    Package::migrate(Path::new("examples/build.cora")).unwrap()
}
fn input(q: &str) -> Input {
    serde_json::from_value(json!({"query":q})).unwrap()
}
#[test]
fn migration_paths_and_budget() {
    let tmp = tempdir().unwrap();
    let root = tmp.path();
    let p = fixture();
    p.save(&root.join("dir"), false).unwrap();
    p.save(&root.join("1"), true).unwrap();
    Package::load(&root.join("dir"))
        .unwrap()
        .save(&root.join("2"), true)
        .unwrap();
    assert_eq!(
        fs::read(root.join("1")).unwrap(),
        fs::read(root.join("2")).unwrap()
    );
    let x = input("Windows LNK2019 on release");
    for name in ["dir", "1", "2"] {
        let m = Package::load(&root.join(name)).unwrap();
        assert_eq!(m.query(&x).unwrap()["source"], "link.md");
        assert_eq!(
            m.render(&x, "responses", "model", 0).unwrap()["input"],
            x.query
        );
        assert_eq!(
            m.render(&x, "responses", "model", 16384).unwrap()["input"],
            m.render(&x, "chat", "other", 16384).unwrap()["messages"][0]["content"]
        );
        assert_eq!(
            trainer::evaluate(&m, Path::new("examples/replay.json")).unwrap()["correct"],
            7
        );
        assert_eq!(p.scores(&x).unwrap(), m.scores(&x).unwrap());
    }
    assert!(p.save(&root.join("dir"), false).is_err());
    assert!(p.save(&root.join("1"), true).is_err());
}
fn replace(root: &Path, name: &str, data: &[u8]) {
    fs::write(root.join(name), data).unwrap();
    let path = root.join("manifest.json");
    let mut m: Value = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
    m["files"][name] = json!(format!("{:x}", Sha256::digest(data)));
    fs::write(path, m.to_string()).unwrap();
}
#[test]
fn scale_and_integrity() {
    let tmp = tempdir().unwrap();
    let root = tmp.path().join("d");
    let p = fixture();
    p.save(&root, false).unwrap();
    let mut cfg = p.inspect()["config"].clone();
    cfg["alpha"] = json!(4);
    replace(&root, "adapter_config.json", cfg.to_string().as_bytes());
    let x = input("LNK2019");
    let scores = Package::load(&root).unwrap().scores(&x).unwrap();
    assert_eq!(scores["link.md"], 2. * p.scores(&x).unwrap()["link.md"]);
    cfg["version"] = json!("9.0");
    replace(&root, "adapter_config.json", cfg.to_string().as_bytes());
    assert!(Package::load(&root).is_err());
    replace(
        &root,
        "adapter_config.json",
        p.inspect()["config"].to_string().as_bytes(),
    );
    fs::write(root.join("LICENSE"), "x").unwrap();
    assert!(Package::load(&root).is_err());
    replace(&root, "LICENSE", b"x");
    replace(
        &root,
        "knowledge/link.md",
        b"---\ntype: Procedure\n---\nchanged",
    );
    assert!(Package::load(&root).is_err());
}
#[test]
fn reject_invalid_weights() {
    let tmp = tempdir().unwrap();
    let root = tmp.path().join("d");
    fixture().save(&root, false).unwrap();
    let name = "adapter_model.safetensors";
    let mut bytes = fs::read(root.join(name)).unwrap();
    let n = bytes.len();
    bytes[n - 8..].copy_from_slice(&f64::NAN.to_le_bytes());
    replace(&root, name, &bytes);
    assert!(Package::load(&root).is_err());
    replace(&root, name, &bytes[..9]);
    assert!(Package::load(&root).is_err());
}
#[test]
fn unsafe_archive_rejected() {
    let dir = tempdir().unwrap();
    let path = dir.path().join("test.cora");
    for filename in [
        "../escape",
        "/escape",
        "knowledge/../bad.md",
        "C:/x",
        "bad\\x",
    ] {
        let mut z = zip::ZipWriter::new(fs::File::create(&path).unwrap());
        z.start_file(filename, zip::write::SimpleFileOptions::default())
            .unwrap();
        z.write_all(b"abc").unwrap();
        z.finish().unwrap();
        assert!(Package::load(&path).is_err());
    }
    assert!(!dir.path().join("escape").exists())
}
#[test]
fn jsonl_replay_and_otlp_features() {
    let tmp = tempdir().unwrap();
    let ds = tmp.path().join("train.jsonl");
    fs::write(
        &ds,
        r#"{"input":{"query":"link","failures":1},"source":"link.md"}
{"input":{"query":"ci","retries":2},"source":"tests.md"}"#,
    )
    .unwrap();
    let p = trainer::train(Path::new("examples/wiki"), &ds).unwrap();
    let span =
        json!({"attributes":[{"key":"lite_skill.telemetry.retries","value":{"intValue":"2"}}]});
    let x = Input::from_span("ci".into(), &span).unwrap();
    assert_ne!(p.scores(&x).unwrap(), p.scores(&input("ci")).unwrap());
    assert!(
        p.query(&Input::from_span("unrelated".into(), &span).unwrap())
            .unwrap()["source"]
            .is_null()
    )
}

#[test]
fn duplicate_central_directory_entry_rejected() {
    let dir = tempdir().unwrap();
    let path = dir.path().join("duplicate.cora");
    fixture().save(&path, true).unwrap();
    let file = fs::OpenOptions::new()
        .read(true)
        .write(true)
        .open(&path)
        .unwrap();
    let mut zip = zip::ZipWriter::new_append(file).unwrap();
    zip.start_file("DUPLICA", zip::write::SimpleFileOptions::default())
        .unwrap();
    zip.write_all(b"extra entry").unwrap();
    drop(zip.finish().unwrap());
    let mut bytes = fs::read(&path).unwrap();
    let positions: Vec<_> = bytes
        .windows(7)
        .enumerate()
        .filter_map(|(i, w)| (w == b"DUPLICA").then_some(i))
        .collect();
    assert_eq!(positions.len(), 2);
    for i in positions {
        bytes[i..i + 7].copy_from_slice(b"LICENSE");
    }
    fs::write(&path, bytes).unwrap();
    let err = Package::load(&path).err().expect("duplicate must fail");
    assert!(err.to_string().contains("duplicate"), "{err}");
}

#[test]
fn reject_ambiguous_text_even_with_fresh_hashes() {
    let tmp = tempdir().unwrap();
    let root = tmp.path().join("package");
    fixture().save(&root, false).unwrap();
    replace(
        &root,
        "evaluation.json",
        br#"{"case":[{"a":1,"\u0061":2}]}"#,
    );
    assert!(Package::load(&root).is_err());
    replace(&root, "evaluation.json", b"{}");
    assert!(Package::load(&root).is_ok());
    replace(&root, "README.md", b"card\r\n");
    assert!(Package::load(&root).is_err());
}
