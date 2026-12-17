use cora_adapter::{Adapter, Input, Wiki};
use serde_json::{Value, from_str, from_value, json};
use std::{
    io::Write,
    process::{Command, Stdio},
};
fn trained() -> (Wiki, Adapter) {
    let w = Wiki::open("examples/wiki".as_ref()).unwrap();
    let m = w
        .train(&from_str::<Vec<_>>(include_str!("../examples/train.json")).unwrap())
        .unwrap();
    (w, m)
}
#[test]
fn paired_replay() {
    let (w, m) = trained();
    let reload: Adapter = from_str(&serde_json::to_string(&m).unwrap()).unwrap();
    let rows: Vec<Value> = from_str(include_str!("../examples/replay.json")).unwrap();
    let mut base = 0;
    for r in &rows {
        let input = from_value(r["input"].clone()).unwrap();
        base += usize::from(w.consult(&w.baseline(), &input).unwrap()["source"] == r["source"]);
        let got = w.consult(&reload, &input).unwrap();
        assert_eq!(got, w.consult(&m, &input).unwrap());
        assert_eq!(got["source"], r["source"]);
    }
    assert_eq!((base, rows.len()), (4, 7));
}
#[test]
fn refuse_drift_and_bad_input() {
    let (w, m) = trained();
    let mut v = serde_json::to_value(m).unwrap();
    v["base"] = json!("stale");
    let x = from_value(json!({"query":"linker"})).unwrap();
    assert!(w.consult(&from_value(v).unwrap(), &x).is_err());
    assert!(from_value::<Input>(json!({"query":"x","path":"private"})).is_err());
    assert!(
        w.train(
            &from_value::<Vec<_>>(json!([{"input":{"query":"abc"},"source":"unknown"}])).unwrap()
        )
        .is_err()
    );
}
#[test]
fn otel() {
    let (w, m) = trained();
    let x=Input::from_span("semver".into(),&json!({"attributes":[{"key":"lite_skill.telemetry.retries","value":{"intValue":"2"}},{"key":"private","value":{"stringValue":"SECRET"}}]})).unwrap();
    let out = w.consult(&m, &x).unwrap();
    assert_eq!(out["source"], "deps.md");
    assert!(!out.to_string().contains("SECRET"));
    assert!(Input::from_span("x".into(),&json!({"attributes":[{"key":"lite_skill.telemetry.retries","value":{"intValue":"-1"}}]})).is_err());
}
#[test]
fn chat_tool_roundtrip() {
    let cli = || Command::new(env!("CARGO_BIN_EXE_portable-skill-adapter"));
    let spec: Value =
        serde_json::from_slice(&cli().arg("schema").output().unwrap().stdout).unwrap();
    assert_eq!(spec["function"]["name"], "consult_skill_v1");
    let dir = std::env::temp_dir().join(format!("luna-{}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let file = dir.join("weights.json");
    assert!(
        cli()
            .args(["train", "examples/wiki", "examples/train.json"])
            .arg(&file)
            .status()
            .unwrap()
            .success()
    );
    let mut child = cli()
        .args(["call", "examples/wiki"])
        .arg(&file)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(br#"{"query":"Windows LNK2019","failures":null,"retries":null}"#)
        .unwrap();
    let result = child.wait_with_output().unwrap();
    assert!(result.status.success());
    let v: Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(v["source"], "link.md");
    std::fs::remove_file(file).unwrap();
    std::fs::remove_dir(dir).unwrap();
}

#[test]
fn one_bundle_two_hosts() {
    use cora_adapter::Bundle;
    let (w, m) = trained();
    let bytes = serde_json::to_vec(&Bundle::pack(&w, m).unwrap()).unwrap();
    let b: Bundle = serde_json::from_slice(&bytes).unwrap();
    for r in from_str::<Vec<Value>>(include_str!("../examples/replay.json")).unwrap() {
        let x = from_value(r["input"].clone()).unwrap();
        let a = b.render(&x, "chat", "example-open").unwrap();
        let c = b.render(&x, "responses", "example-closed").unwrap();
        assert_eq!(a["messages"][0]["content"], c["input"]);
        if let Some(page) = r["source"].as_str() {
            assert!(c["input"].as_str().unwrap().contains(page))
        } else {
            assert_eq!(c["input"], r["input"]["query"])
        }
    }
    let mut bad: Value = serde_json::from_slice(&bytes).unwrap();
    bad["pages"]["link.md"] = json!("changed");
    let x = from_value(json!({"query":"LNK2019"})).unwrap();
    assert!(
        from_value::<Bundle>(bad)
            .unwrap()
            .render(&x, "chat", "example")
            .is_err()
    );
}
