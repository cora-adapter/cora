use cora_adapter::{Result, Wiki};
use serde_json::{Value, from_str, json};
use std::{
    env, fs,
    io::{self, Read},
};
fn input() -> Result<cora_adapter::Input> {
    let mut buf = String::new();
    io::stdin().take(32769).read_to_string(&mut buf)?;
    if buf.len() > 32768 {
        return Err("oversized arguments".into());
    }
    Ok(from_str(&buf)?)
}
pub fn run() -> Result<()> {
    use cora_adapter::Bundle;
    let args: Vec<_> = env::args().skip(1).collect();
    match args.as_slice() {
        [cmd, root, data, out] if cmd == "pack" => {
            let wiki = Wiki::open(root.as_ref())?;
            let adapter = wiki.train(&from_str::<Vec<_>>(&fs::read_to_string(data)?)?)?;
            let bundle = Bundle::pack(&wiki, adapter)?;
            serde_json::to_writer(fs::File::create_new(out)?, &bundle)?;
        }
        [cmd, path, format, model] if cmd == "render" => {
            let bundle: Bundle = from_str(&fs::read_to_string(path)?)?;
            println!("{}", bundle.render(&input()?, format, model)?);
        }
        [cmd] if cmd == "schema" => {
            let mut spec: Value = from_str(include_str!("../tool.json"))?;
            spec.as_object_mut().unwrap().remove("type");
            println!("{}", json!({"type":"function","function":spec}));
        }
        [cmd, root, data, out] if cmd == "train" => {
            let wiki = Wiki::open(root.as_ref())?;
            let model = wiki.train(&from_str::<Vec<_>>(&fs::read_to_string(data)?)?)?;
            serde_json::to_writer(fs::File::create_new(out)?, &model)?;
        }
        [cmd, root, weights] if cmd == "call" => {
            let wiki = Wiki::open(root.as_ref())?;
            let model = if weights == "-" {
                wiki.baseline()
            } else {
                from_str(&fs::read_to_string(weights)?)?
            };
            println!("{}", wiki.consult(&model, &input()?)?);
        }
        _ => {
            return Err(
                "expected schema | train WIKI DATA NEW_FILE | call WIKI ADAPTER_OR_DASH | pack WIKI DATA NEW_FILE | render BUNDLE chat|responses MODEL".into(),
            );
        }
    }
    Ok(())
}
