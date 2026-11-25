using System.Reflection;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.GameActions.Multiplayer;
using MegaCrit.Sts2.Core.Modding;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Models.Characters;
using NaviaMod.Content.Cards;
using NaviaMod.Content.Relics;
using NaviaMod.Content.Visuals;
using STS2RitsuLib.Content;
using STS2RitsuLib.Interop.AutoRegistration;
using STS2RitsuLib.Models;
using static Fixture;

internal static class VisualCases
{
    public static async Task Run()
    {
        Require(typeof(NaviaVisualHooks).GetCustomAttribute<RegisterSingletonAttribute>() != null, "Visual singleton lacks discovery registration");
        var definition = Canonical<NaviaVisualHooks>();
        ModContentRegistry.For("STS2-Navia").RegisterSingleton<NaviaVisualHooks>();
        var a = Player(); var b = Player(); var other = Player(new Ironclad());
        var run = Fixture.Run(a, b, other);
        Type runtime = typeof(HookedSingletonModel).Assembly.GetType("STS2RitsuLib.Models.HookedSingletonRuntime", true)!;
        const BindingFlags lifecycle = BindingFlags.Static | BindingFlags.NonPublic;
        // Replay RitsuLib's real run-instantiation boundary without starting the game.
        runtime.GetMethod("Create", lifecycle)!.Invoke(null, [run]);
#if MOD_GAME_0114_0
        var state = new CombatState(runState: run, runModels: run.RunModels);
        foreach (RunModel model in run.RunModels)
        {
            model.OnRunCreated(run);
            model.OnCombatEntered(state);
        }
        IEnumerable<AbstractModel> Subscribers() => state.RunModels;
#else
        var state = new CombatState(runState: run);
        runtime.GetMethod("BindCombat", lifecycle)!.Invoke(null, [state]);
        IEnumerable<AbstractModel> Subscribers() => ModHelper.IterateAllCombatStateSubscribers(state);
#endif
        var allies = (List<Creature>)typeof(CombatState).GetField("_allies", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(state)!;
        allies.AddRange(new[] { a.Creature, b.Creature, other.Creature });
        var listeners = Subscribers().OfType<NaviaVisualHooks>().ToArray();
        Require(listeners.Length == 1 && !ReferenceEquals(listeners[0], definition), "Expected exactly one run-local visual instance");
        var ctx = new ThrowingPlayerChoiceContext();
        await listeners[0].BeforeCombatStart();
        Require(Boundaries.Visuals.Single().Action == "Prewarm", "Combat prewarm missing");
        foreach (RelicModel? relic in new RelicModel?[] { new RosulaEmblem(), new RosulaFragrance(), null })
        {
            Field(a, "_relics", relic is null ? new List<RelicModel>() : new List<RelicModel> { relic });
            Boundaries.Visuals.Clear();
            foreach (var listener in Subscribers())
            {
                await listener.AfterPlayerTurnStart(ctx, a);
                await listener.AfterPlayerTurnStart(ctx, b);
                await listener.AfterPlayerTurnStart(ctx, other);
                await listener.AfterCurrentHpChanged(a.Creature, -1);
                await listener.AfterCardPlayed(ctx, Play(Card<QuickReload>(a)));
                await listener.AfterCardPlayed(ctx, Play(Card<QuickReload>(other)));
                await listener.AfterCardPlayed(ctx, Play(Card<GoldenRoseCannon>(a)));
                await listener.AfterCurrentHpChanged(other.Creature, -1);
            }
            Require(Boundaries.Visuals.SequenceEqual(new[] {
                ("Refresh", (Creature?)a.Creature), ("Refresh", (Creature?)b.Creature),
                ("Refresh", (Creature?)a.Creature), ("PlaySkill", (Creature?)a.Creature)
            }), "Visual routing depends on relic or targets another character");
        }
        Console.WriteLine("PASS visuals: native subscription, prewarm, both relics/no relic and multiplayer routing");
    }
}
