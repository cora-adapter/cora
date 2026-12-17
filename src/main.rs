use clap::{Parser, Subcommand};
use cora_adapter::{Input, Package, Result, trainer};
use serde_json::{Value, json};
use std::{
    fs,
    io::{self, Read},
    path::PathBuf,
};
mod legacy;
#[derive(Parser)]
#[command(
    version,
    about = "CoRA • Portable context adapters",
    after_help = "All operations are local. Results are JSON. Use a new destination for each write."
)]
struct Args {
    #[command(subcommand)]
    command: Command,
}
#[derive(Subcommand)]
enum Command {
    /// Create a starter project with synthetic examples.
    Init { path: PathBuf },
    /// Train from labeled JSONL or a JSON array.
    Train {
        #[arg(long)]
        dataset: PathBuf,
        #[arg(long)]
        knowledge: PathBuf,
        #[arg(long)]
        output: PathBuf,
    },
    /// Check integrity and show profile and parameter counts.
    Inspect { path: PathBuf },
    /// Check the package without printing its contents.
    Validate { path: PathBuf },
    /// Write a deterministic .cora archive.
    Pack {
        path: PathBuf,
        #[arg(long)]
        output: PathBuf,
    },
    /// Write an inspectable folder.
    Unpack {
        path: PathBuf,
        #[arg(long)]
        output: PathBuf,
    },
    /// Convert a legacy v1 JSON bundle to a folder.
    Migrate {
        path: PathBuf,
        #[arg(long)]
        output: PathBuf,
    },
    /// Select a procedure. Omit --input for JSON on stdin.
    Query {
        path: PathBuf,
        #[arg(long)]
        input: Option<String>,
        #[arg(long)]
        scores: bool,
    },
    /// Build a request locally without sending it.
    Render {
        path: PathBuf,
        #[arg(long, default_value = "chat")]
        format: String,
        #[arg(long, default_value = "example")]
        model: String,
        #[arg(long)]
        input: Option<String>,
        #[arg(long, default_value_t = 16384)]
        max_context_bytes: usize,
    },
    /// Score labeled examples, including null labels.
    Evaluate {
        path: PathBuf,
        #[arg(long)]
        dataset: PathBuf,
    },
    /// Print the Chat Completions tool schema.
    Schema,
}
fn read(q: Option<String>) -> Result<Input> {
    if let Some(query) = q {
        return Ok(Input {
            query,
            retries: None,
            failures: None,
        });
    }
    let mut buf = vec![];
    io::stdin().take(32769).read_to_end(&mut buf)?;
    if buf.len() > 32768 {
        return Err("oversized input".into());
    }
    Ok(serde_json::from_slice(&buf)?)
}
fn execute() -> Result<Value> {
    use Command::*;
    let output = match Args::parse().command {
        Init { path } => {
            fs::create_dir(&path)?;
            let root = path.join("knowledge");
            fs::create_dir(&root)?;
            for (name, body) in [
                ("deps.md", include_str!("../examples/wiki/deps.md")),
                ("link.md", include_str!("../examples/wiki/link.md")),
                ("tests.md", include_str!("../examples/wiki/tests.md")),
                ("index.md", include_str!("../examples/wiki/index.md")),
            ] {
                fs::write(root.join(name), body)?
            }
            for (name, rows) in [
                ("train.jsonl", include_str!("../examples/train.json")),
                ("heldout.jsonl", include_str!("../examples/replay.json")),
            ] {
                let rows: Vec<Value> = serde_json::from_str(rows)?;
                fs::write(
                    path.join(name),
                    rows.iter().map(|v| format!("{v}\n")).collect::<String>(),
                )?
            }
            path
        }
        Train {
            dataset,
            knowledge,
            output,
        } => {
            trainer::train(&knowledge, &dataset)?.save(&output, false)?;
            output
        }
        Pack { path, output } => {
            Package::load(&path)?.save(&output, true)?;
            output
        }
        Unpack { path, output } => {
            Package::load(&path)?.save(&output, false)?;
            output
        }
        Migrate { path, output } => {
            Package::migrate(&path)?.save(&output, false)?;
            output
        }
        Inspect { path } => return Ok(Package::load(&path)?.inspect()),
        Validate { path } => {
            Package::load(&path)?;
            return Ok(json!({"valid":true}));
        }
        Query {
            path,
            input,
            scores,
        } => {
            let p = Package::load(&path)?;
            let x = read(input)?;
            let mut result = p.query(&x)?;
            if scores {
                result["scores"] = json!(p.scores(&x)?)
            }
            return Ok(result);
        }
        Render {
            path,
            format,
            model,
            input,
            max_context_bytes,
        } => {
            let x = read(input)?;
            if format == "text" {
                return Ok(
                    json!({"text":Package::load(&path)?.render(&x,"responses",&model,max_context_bytes)?["input"]}),
                );
            }
            return Package::load(&path)?.render(&x, &format, &model, max_context_bytes);
        }
        Evaluate { path, dataset } => return trainer::evaluate(&Package::load(&path)?, &dataset),
        Schema => {
            let mut s: Value = serde_json::from_str(include_str!("../tool.json"))?;
            s.as_object_mut().unwrap().remove("type");
            return Ok(json!({"type":"function","function":s}));
        }
    };
    Ok(json!({"output":output}))
}
fn main() {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let compat = matches!(args.first().map(String::as_str), Some("call"))
        || (args.len() == 4
            && matches!(args[0].as_str(), "train" | "pack" | "render")
            && !args[2].starts_with("--"));
    let r = if compat {
        legacy::run()
    } else {
        execute().map(|v| println!("{v}"))
    };
    if let Err(e) = r {
        eprintln!("cora: {e}");
        std::process::exit(1)
    }
}
