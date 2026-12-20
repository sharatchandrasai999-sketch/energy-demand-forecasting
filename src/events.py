"""Known real-world events used to explain days the model got badly wrong (shared by the app and the website)."""
import pandas as pd

EVENT_RANGES = [
    ("2012-10-29", "2012-11-02", "🌀 Hurricane Sandy",
     "Landfall in New Jersey on 29 Oct 2012. Millions of homes lost power, so demand fell up to 33% below forecast."),
    ("2011-08-28", "2011-08-29", "🌀 Hurricane Irene",
     "Hit New Jersey on 28 Aug 2011, knocking out power across the region."),
    ("2012-06-30", "2012-06-30", "⛈️ June 2012 derecho",
     "A violent windstorm on the evening of 29 Jun 2012 cut power to millions in the mid-Atlantic during a heatwave."),
    ("2014-01-07", "2014-01-07", "🥶 Polar vortex",
     "Record cold in January 2014 pushed demand above what the model expected."),
    ("2015-02-16", "2015-02-21", "🥶 Extreme cold snap", "Bitter cold (around -8 to -12°C daily average) drove heating demand above forecast."),
    ("2009-12-24", "2009-12-25", "🎄 Christmas Eve / Day", "Christmas Eve isn't in the federal holiday calendar, so the model didn't expect the drop."),
    ("2015-11-27", "2015-11-27", "🦃 Day after Thanksgiving", "Many offices close, but it isn't an official holiday, so the model missed it."),
    ("2014-11-28", "2014-11-28", "🦃 Day after Thanksgiving", "Many offices close, but it isn't an official holiday, so the model missed it."),
    ("2012-04-06", "2012-04-06", "✝️ Good Friday", "Not a federal holiday, but many businesses close."),
    ("2015-04-03", "2015-04-03", "✝️ Good Friday", "Not a federal holiday, but many businesses close."),
    ("2013-05-27", "2013-05-27", "🇺🇸 Memorial Day", "A bigger drop than the model learned for this holiday."),
    ("2008-06-09", "2008-06-10", "🔥 Early-summer heatwave", "Heat early in the season, before the model's usual summer pattern."),
    ("2013-07-18", "2013-07-19", "🔥 July 2013 heatwave", "Several very hot days in a row; buildings heat up and AC runs harder."),
]


def label_event(date):
    for a, b, name, why in EVENT_RANGES:
        if pd.Timestamp(a) <= date <= pd.Timestamp(b):
            return name, why
    return "❓ Not explained yet", "No known event found. Could be a data issue or a local event worth investigating."
