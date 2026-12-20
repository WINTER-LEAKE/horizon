//! One-shot: write the data a prepared 1.21.11 folder leaves to code.
fn main() {
    let root = std::env::args().nth(1).expect("prepared root");
    let root = std::path::Path::new(&root);
    horizon_prepare::synthesize_worldgen_tags(root).expect("worldgen tags");
    horizon_prepare::synthesize_recipes(root).expect("recipes");
    horizon_prepare::synthesize_fuels(root).expect("fuels");
    horizon_prepare::synthesize_trades(root).expect("trades");
}
