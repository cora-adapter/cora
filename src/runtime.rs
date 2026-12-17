use super::*;
impl Package {
    pub fn query(&self, input: &Input) -> Result<Value> {
        self.wiki.consult(&self.adapter, input)
    }
    pub fn scores(&self, input: &Input) -> Result<BTreeMap<String, f64>> {
        let (_, s) = self.wiki.forward(&self.adapter, &input.features()?);
        if s.iter().any(|v| !v.is_finite()) {
            return Err("non-finite score".into());
        }
        Ok(self
            .wiki
            .pages
            .iter()
            .map(|p| p.id.clone())
            .zip(s)
            .collect())
    }
    /// Absolute UTF-8 byte ceiling on the extra text, never truncate a procedure.
    pub fn render(&self, input: &Input, format: &str, model: &str, budget: usize) -> Result<Value> {
        let result = self.query(input)?;
        let out = render_result(input, format, model, result)?;
        let text = if format == "chat" {
            &out["messages"][0]["content"]
        } else {
            &out["input"]
        };
        if text.as_str().ok_or("render failure")?.len() - input.query.len() > budget {
            return render_result(input, format, model, json!({"status":"abstain"}));
        }
        Ok(out)
    }
}
