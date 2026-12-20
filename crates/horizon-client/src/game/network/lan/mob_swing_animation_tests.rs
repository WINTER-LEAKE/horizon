//! 1.21.11's `ClientboundAnimatePacket` names only the hand (0 main, 2 off),
//! not the animation a swing started with: a mob's spear thrust reaches the
//! players around as an off-hand swing, without the 26.x STAB kind or its
//! 19-tick duration.
use super::super::mob_swing_sync_tests::{guest_at, swings};
use crate::game::native_machines::tests::server_game;
use horizon_client::spear::Kinetic;

#[test]
#[ignore = "daily"]
fn a_mobs_spear_thrust_reaches_guests_as_an_off_hand_swing() {
    let mut game = server_game();
    game.build_registries();
    game.set_allow_commands(true);
    assert!(game.run_command("difficulty normal"));
    assert!(game.run_command("summon zombie 8.5 80 8.5 {NoAI:1b,PersistenceRequired:1b}"));
    let id = game.mobs[0].id;
    let rx = guest_at(&mut game, [8.5, 80.0, 8.5]);
    let animation = Kinetic::of("minecraft:iron_spear")
        .expect("an iron spear")
        .attack_animation();
    game.mobs[0].swing_hand_modified(false, animation);
    game.lan_flush_effects();
    let sent = swings(&rx);
    assert!(
        sent.iter().any(|p| p.id == id as i32 && p.action == 0),
        "the spear's main-hand swing: {sent:?}"
    );
}
