using NaviaMod.Content.Cards;
using NaviaMod.Content.Powers;

namespace Sts2Mod.Foreseer;

internal static class NaviaForecasts
{
    public static void Subscribe(string modId)
        => ForeseerCardAdapter.Subscribe(modId, card => card is DoubleBarrel or PassionFire, Play);

    private static void Play(ForecastPlay forecast)
    {
        if (forecast.Card is DoubleBarrel)
        {
            forecast.Attack(forecast.Count("Hits"));
            return;
        }
        // Load changes both outgoing damage and the decision to add a second attack.
        // Until both effects are modeled in shadow state, withhold the loaded prediction.
        if (forecast.Card.Owner.Creature.GetPowerAmount<LoadPower>() != 0)
        {
            throw new ForecastUnavailable();
        }
        forecast.Attack(1);
    }
}
