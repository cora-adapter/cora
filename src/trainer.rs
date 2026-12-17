use super::*;
pub fn rows<T: serde::de::DeserializeOwned>(path: &Path) -> Result<Vec<T>> {
    let text = fs::read_to_string(path)?;
    if text.trim_start().starts_with('[') {
        return Ok(serde_json::from_str(&text)?);
    }
    text.lines()
        .enumerate()
        .filter(|(_, s)| !s.trim().is_empty())
        .map(|(i, s)| serde_json::from_str(s).map_err(|e| format!("line {}: {e}", i + 1).into()))
        .collect()
}
pub fn train(root: &Path, dataset: &Path) -> Result<Package> {
    let wiki = Wiki::open(root)?;
    let m = wiki.train(&rows(dataset)?)?;
    let path = root.join("index.md");
    let index = if path.is_file() && !path.is_symlink() {
        Some(fs::read_to_string(path)?.replace("\r\n", "\n"))
    } else {
        None
    };
    Package::create(&wiki, m, index)
}
pub fn evaluate(p: &Package, dataset: &Path) -> Result<Value> {
    let cases: Vec<Value> = rows(dataset)?;
    let mut correct = 0;
    let mut abstained = 0;
    let mut harmful = 0;
    if cases.is_empty() {
        return Err("empty evaluation".into());
    }
    for row in &cases {
        let y = row.get("source").ok_or("missing source")?;
        if !y.is_null() && !p.wiki.pages.iter().any(|page| y == &page.id) {
            return Err("unknown label".into());
        }
        let got = p.query(&serde_json::from_value(row["input"].clone())?)?;
        correct += usize::from(&got["source"] == y);
        abstained += usize::from(got["source"].is_null());
        harmful += usize::from(!got["source"].is_null() && &got["source"] != y);
    }
    Ok(
        json!({"cases":cases.len(),"correct":correct,"accuracy":correct as f64/cases.len() as f64,"abstentions":abstained,"wrong_retrievals":harmful}),
    )
}
