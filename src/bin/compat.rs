#[path = "../legacy.rs"]
mod legacy;
fn main() -> cora_adapter::Result<()> {
    legacy::run()
}
