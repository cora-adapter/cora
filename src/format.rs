//! Portable package codec. All entry points converge on the same validation.
use super::*;
use safetensors::tensor::{Dtype, SafeTensors, TensorView, serialize};
use std::io::{Read, Write};
use zip::{CompressionMethod, ZipArchive, ZipWriter, write::SimpleFileOptions};
type Files = BTreeMap<String, Vec<u8>>;
const A: &str = "router.lora_A.weight";
const B: &str = "router.lora_B.weight";
const MAX: usize = 64 * 1024 * 1024;
const COUNT: usize = 4096;
const CONFIG: &str = "adapter_config.json";
const MODEL: &str = "adapter_model.safetensors";
const VOCAB: &str = "vocabulary.json";
const MANIFEST: &str = "manifest.json";
const INDEX: &str = "knowledge/index.md";
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Config {
    format: String,
    version: String,
    architecture: String,
    rank: usize,
    alpha: f64,
    pages: Vec<String>,
    base: String,
}
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    files: BTreeMap<String, String>,
}
// Validate object keys before serde_json can collapse duplicates into a map.
// Includes nested evaluation objects and the SafeTensors header.
struct UniqueJson;
impl<'de> serde::Deserialize<'de> for UniqueJson {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> std::result::Result<Self, D::Error> {
        d.deserialize_any(UniqueJson)
    }
}
impl<'de> serde::de::Visitor<'de> for UniqueJson {
    type Value = Self;
    fn expecting(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
        f.write_str("JSON without repeated keys")
    }
    fn visit_map<M: serde::de::MapAccess<'de>>(
        self,
        mut map: M,
    ) -> std::result::Result<Self, M::Error> {
        let mut seen = BTreeSet::new();
        while let Some(key) = map.next_key::<String>()? {
            if !seen.insert(key) {
                return Err(serde::de::Error::custom("duplicate JSON key"));
            }
            map.next_value::<UniqueJson>()?;
        }
        Ok(self)
    }
    fn visit_seq<S: serde::de::SeqAccess<'de>>(
        self,
        mut seq: S,
    ) -> std::result::Result<Self, S::Error> {
        while seq.next_element::<UniqueJson>()?.is_some() {}
        Ok(self)
    }
    fn visit_str<E>(self, _: &str) -> std::result::Result<Self, E> {
        Ok(self)
    }
    fn visit_bool<E>(self, _: bool) -> std::result::Result<Self, E> {
        Ok(self)
    }
    fn visit_unit<E>(self) -> std::result::Result<Self, E> {
        Ok(self)
    }
    fn visit_i64<E>(self, _: i64) -> std::result::Result<Self, E> {
        Ok(self)
    }
    fn visit_u64<E>(self, _: u64) -> std::result::Result<Self, E> {
        Ok(self)
    }
    fn visit_f64<E>(self, _: f64) -> std::result::Result<Self, E> {
        Ok(self)
    }
}
fn validate_text(files: &Files) -> Result<()> {
    for (name, bytes) in files {
        if name == MODEL {
            let prefix = bytes.get(..8).ok_or("missing header size")?;
            let len = usize::try_from(u64::from_le_bytes(prefix.try_into()?))?;
            serde_json::from_slice::<UniqueJson>(
                bytes[8..].get(..len).ok_or("invalid header size")?,
            )?;
            continue;
        }
        let text = std::str::from_utf8(bytes)?;
        if text.starts_with('\u{feff}') || text.contains('\r') {
            return Err("expected LF and no BOM".into());
        }
        if name.ends_with(".json") {
            serde_json::from_slice::<UniqueJson>(bytes)?;
        }
    }
    Ok(())
}
fn hashes(files: &Files) -> BTreeMap<String, String> {
    files
        .iter()
        .filter(|(k, _)| k.as_str() != MANIFEST)
        .map(|(k, v)| (k.clone(), format!("{:x}", Sha256::digest(v))))
        .collect()
}
fn page_id(s: &str) -> bool {
    let Some(stem) = s.strip_suffix(".md") else {
        return false;
    };
    !stem.is_empty()
        && stem.len() <= 120
        && stem
            .bytes()
            .all(|x| x.is_ascii_alphanumeric() || x == b'-' || x == b'_')
        && !matches!(
            stem.to_ascii_lowercase().as_str(),
            "con"
                | "prn"
                | "aux"
                | "nul"
                | "index"
                | "com1"
                | "com2"
                | "com3"
                | "com4"
                | "com5"
                | "com6"
                | "com7"
                | "com8"
                | "com9"
                | "lpt1"
                | "lpt2"
                | "lpt3"
                | "lpt4"
                | "lpt5"
                | "lpt6"
                | "lpt7"
                | "lpt8"
                | "lpt9"
        )
}
fn allowed(k: &str) -> bool {
    matches!(
        k,
        CONFIG | MODEL | VOCAB | MANIFEST | INDEX | "LICENSE" | "README.md" | "evaluation.json"
    ) || k.strip_prefix("knowledge/").is_some_and(page_id)
}
fn insert(files: &mut Files, seen: &mut BTreeSet<String>, k: String, v: Vec<u8>) -> Result<()> {
    if files.len() >= COUNT || !allowed(&k) || !seen.insert(k.to_ascii_lowercase()) {
        return Err(format!("invalid or duplicate entry {k}").into());
    }
    files.insert(k, v);
    Ok(())
}
fn read_limited(r: impl Read, left: &mut usize) -> Result<Vec<u8>> {
    let mut bytes = vec![];
    r.take(*left as u64 + 1).read_to_end(&mut bytes)?;
    *left = left
        .checked_sub(bytes.len())
        .ok_or("package exceeds size limit")?;
    Ok(bytes)
}
fn read_files(path: &Path) -> Result<Files> {
    let mut files = Files::new();
    let mut seen = BTreeSet::new();
    let mut left = MAX;
    if path.symlink_metadata()?.file_type().is_symlink() {
        return Err("symlink".into());
    }
    if path.is_dir() {
        for dir in ["", "knowledge"] {
            for e in fs::read_dir(path.join(dir))? {
                let e = e?;
                let name = e.file_name().into_string().map_err(|_| "bad path")?;
                if dir.is_empty() && name == "knowledge" && e.file_type()?.is_dir() {
                    continue;
                }
                if !e.file_type()?.is_file() {
                    return Err("expected regular file".into());
                }
                let key = if dir.is_empty() {
                    name
                } else {
                    format!("knowledge/{name}")
                };
                insert(
                    &mut files,
                    &mut seen,
                    key,
                    read_limited(fs::File::open(e.path())?, &mut left)?,
                )?;
            }
        }
    } else {
        use std::io::{Seek, SeekFrom};
        let mut f = fs::File::open(path)?;
        if f.metadata()?.len() > MAX as u64 + 1048576 {
            return Err("oversize archive".into());
        }
        // The ZIP reader indexes by name, so a duplicate can disappear from len().
        // This small profile excludes ZIP64, split archives and trailing comments.
        let mut end = [0; 22];
        f.seek(SeekFrom::End(-22))?;
        f.read_exact(&mut end)?;
        let count = u16::from_le_bytes([end[10], end[11]]) as usize;
        if end[..8] != *b"PK\x05\x06\0\0\0\0"
            || end[8..10] != end[10..12]
            || end[20..] != [0, 0]
            || count > COUNT
        {
            return Err("invalid CoRA ZIP directory".into());
        }
        let mut zip = ZipArchive::new(f)?;
        if zip.len() != count {
            return Err("duplicate ZIP entries".into());
        }
        for i in 0..zip.len() {
            let mut entry = zip.by_index(i)?;
            if entry.compression() != CompressionMethod::Stored
                || entry.is_symlink()
                || entry.is_dir()
                || entry.size() > left as u64
            {
                return Err("invalid archive member".into());
            }
            let k = entry.name().to_owned();
            insert(
                &mut files,
                &mut seen,
                k,
                read_limited(&mut entry, &mut left)?,
            )?;
        }
    }
    Ok(files)
}
fn write_new(path: &Path, files: &Files, archive: bool) -> Result<()> {
    if path.try_exists()? {
        return Err("destination exists".into());
    }
    let parent = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    if archive {
        let mut tmp = tempfile::NamedTempFile::new_in(parent)?;
        let mut z = ZipWriter::new(&mut tmp);
        for (k, v) in files {
            z.start_file(
                k,
                SimpleFileOptions::default()
                    .compression_method(CompressionMethod::Stored)
                    .last_modified_time(zip::DateTime::default())
                    .unix_permissions(0o644),
            )?;
            z.write_all(v)?;
        }
        z.finish()?;
        tmp.persist_noclobber(path)?;
    } else {
        let tmp = tempfile::tempdir_in(parent)?;
        fs::create_dir(tmp.path().join("knowledge"))?;
        for (k, v) in files {
            fs::write(tmp.path().join(k), v)?
        }
        // Transient Windows file scanning can hold an open handle after a write.
        for i in 0..=5 {
            match fs::rename(tmp.path(), path) {
                Ok(()) => break,
                Err(e)
                    if cfg!(windows)
                        && e.kind() == std::io::ErrorKind::PermissionDenied
                        && i < 5
                        && !path.try_exists()? =>
                {
                    std::thread::sleep(std::time::Duration::from_millis(25 << i))
                }
                Err(e) => return Err(e.into()),
            }
        }
    }
    Ok(())
}
fn tensor(buf: &SafeTensors<'_>, key: &str, shape: [usize; 2]) -> Result<Vec<f64>> {
    let t = buf.tensor(key)?;
    if t.dtype() != Dtype::F64 || t.shape() != shape {
        return Err(format!("invalid {key}").into());
    }
    let v: Vec<_> = t
        .data()
        .chunks_exact(8)
        .map(|s| f64::from_le_bytes(s.try_into().unwrap()))
        .collect();
    if v.iter().any(|x| !x.is_finite()) {
        return Err("nonfinite weight".into());
    }
    Ok(v)
}
/// A validated, self-contained retrieval adapter.
pub struct Package {
    pub(crate) wiki: Wiki,
    pub(crate) adapter: Adapter,
    config: Config,
    files: Files,
}
impl Package {
    pub fn load(path: &Path) -> Result<Self> {
        Self::decode(read_files(path)?)
    }
    fn decode(files: Files) -> Result<Self> {
        if files.len() > COUNT || files.values().map(Vec::len).sum::<usize>() > MAX {
            return Err("package exceeds limit".into());
        }
        let get = |k: &str| files.get(k).ok_or_else(|| format!("missing {k}"));
        validate_text(&files)?;
        let manifest: Manifest = serde_json::from_slice(get(MANIFEST)?)?;
        if manifest.files != hashes(&files) {
            return Err("manifest mismatch".into());
        }
        let c: Config = serde_json::from_slice(get(CONFIG)?)?;
        if c.format != "cora"
            || c.version != "1.0-rc.1"
            || c.architecture != "lexical-rank2"
            || c.rank != 2
            || c.alpha <= 0.
            || !c.alpha.is_finite()
        {
            return Err("unsupported CoRA profile".into());
        }
        for key in ["LICENSE", "README.md", INDEX] {
            if std::str::from_utf8(get(key)?)?.trim().is_empty() {
                return Err("empty text".into());
            }
        }
        if !serde_json::from_slice::<Value>(get("evaluation.json")?)?.is_object() {
            return Err("invalid evaluation".into());
        }
        let terms: Vec<String> = serde_json::from_slice(get(VOCAB)?)?;
        let n = terms.len();
        if n == 0
            || terms.iter().any(String::is_empty)
            || !terms.windows(2).all(|p| p[0] < p[1])
            || c.pages.len() + 8 != files.len()
            || !c.pages.windows(2).all(|p| p[0] < p[1])
        {
            return Err("invalid vocabulary or pages".into());
        }
        let mut pages = vec![];
        let mut seen = BTreeSet::new();
        for id in &c.pages {
            if !page_id(id) || !seen.insert(id.to_ascii_lowercase()) {
                return Err("invalid page id".into());
            }
            let body = std::str::from_utf8(get(&format!("knowledge/{id}"))?)?.to_owned();
            let (front, text) = body
                .strip_prefix("---\n")
                .and_then(|s| s.split_once("\n---\n"))
                .ok_or("missing OKF header")?;
            if !front.lines().any(|s| {
                s.strip_prefix("type:")
                    .is_some_and(|x| !x.trim().is_empty())
            }) || text.trim().is_empty()
                || text.len() > 8192
            {
                return Err("invalid OKF page".into());
            }
            pages.push(Page {
                id: id.clone(),
                terms: tokens(&body),
                body,
            });
        }
        let wiki = Wiki::index(pages)?;
        if wiki.digest != c.base {
            return Err("knowledge digest mismatch".into());
        }
        let buf = SafeTensors::deserialize(get(MODEL)?)?;
        if buf.len() != 2 {
            return Err("expected two factors".into());
        }
        let a = tensor(&buf, A, [2, n])?;
        let b = tensor(&buf, B, [c.pages.len(), 2])?;
        let adapter = Adapter {
            base: c.base.clone(),
            a: terms
                .into_iter()
                .enumerate()
                .map(|(i, k)| (k, [a[i], a[n + i]]))
                .collect(),
            b: b.chunks_exact(2)
                .map(|v| [v[0] * (c.alpha / 2.), v[1] * (c.alpha / 2.)])
                .collect(),
        };
        if adapter.b.iter().flatten().any(|v| !v.is_finite()) {
            return Err("invalid scale".into());
        }
        Ok(Self {
            wiki,
            adapter,
            config: c,
            files,
        })
    }
    pub fn migrate(path: &Path) -> Result<Self> {
        let legacy: Bundle =
            serde_json::from_slice(&read_limited(fs::File::open(path)?, &mut { MAX })?)?;
        let wiki = legacy.checked_wiki()?;
        Self::create(&wiki, legacy.adapter, None)
    }
    pub fn create(w: &Wiki, m: Adapter, index: Option<String>) -> Result<Self> {
        if m.base != w.digest {
            return Err("wiki mismatch".into());
        }
        let mut files = Files::new();
        let pages: Vec<_> = w.pages.iter().map(|p| p.id.clone()).collect();
        let c = Config {
            format: "cora".into(),
            version: "1.0-rc.1".into(),
            architecture: "lexical-rank2".into(),
            rank: 2,
            alpha: 2.,
            pages,
            base: m.base,
        };
        let n = m.a.len();
        let a: Vec<_> = (0..2)
            .flat_map(|i| m.a.values().map(move |x| x[i]))
            .flat_map(f64::to_le_bytes)
            .collect();
        let b: Vec<_> =
            m.b.iter()
                .flatten()
                .copied()
                .flat_map(f64::to_le_bytes)
                .collect();
        let weights = serialize(
            [
                (A, TensorView::new(Dtype::F64, vec![2, n], &a)?),
                (B, TensorView::new(Dtype::F64, vec![m.b.len(), 2], &b)?),
            ],
            None,
        )?;
        files.insert(MODEL.into(), weights);
        files.insert(CONFIG.into(), serde_json::to_vec_pretty(&c)?);
        files.insert(
            VOCAB.into(),
            serde_json::to_vec_pretty(&m.a.keys().collect::<Vec<_>>())?,
        );
        for p in &w.pages {
            files.insert(format!("knowledge/{}", p.id), p.body.as_bytes().to_vec());
        }
        let default_index = || {
            format!(
                "# Procedures\n\n{}",
                c.pages
                    .iter()
                    .map(|p| format!("- [{p}]({p})\n"))
                    .collect::<String>()
            )
        };
        files.insert(
            INDEX.into(),
            index.unwrap_or_else(default_index).into_bytes(),
        );
        files.insert("README.md".into(),b"# CoRA retrieval adapter\n\nLocal, supervised rank-two procedure selection. Verify sources and permissions before sharing. No foundation model weights.\n".to_vec());
        files.insert("LICENSE".into(),b"No license granted by the exporter. Supply an authorized license before distribution.\n".to_vec());
        files.insert(
            "evaluation.json".into(),
            br#"{"status":"unevaluated"}"#.to_vec(),
        );
        files.insert(
            MANIFEST.into(),
            serde_json::to_vec_pretty(&Manifest {
                files: hashes(&files),
            })?,
        );
        Self::decode(files)
    }
    pub fn save(&self, path: &Path, archive: bool) -> Result<()> {
        write_new(path, &self.files, archive)
    }
    pub fn inspect(&self) -> Value {
        json!({"config":self.config,"features":self.adapter.a.len(),"files":hashes(&self.files),"parameters":2*(self.adapter.a.len()+self.adapter.b.len())})
    }
}
