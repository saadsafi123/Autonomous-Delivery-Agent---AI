Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**Exact answers (pgmpy, variable elimination, our tables)**

| question | query | exact answer |
|---|---|---|
| Q1 delay on a rainy rush-hour day | P(delay=yes given weather=rain, rush_hour=yes) | 0.4085 |
| Q2 delay with an event, weather unknown | P(delay=yes given public_event=yes) | 0.3106 |
| Q3 was there an event, given a delay (diagnosis) | P(public_event=yes given delay=yes) | 0.2771 |
| Q4a event, given high congestion | P(public_event=yes given congestion=high) | 0.3486 |
| Q4b ... and it is also rush hour (explaining away) | P(public_event=yes given congestion=high, rush_hour=yes) | 0.2874 |
| Q5 delay in a storm, tired driver, jam | P(delay=yes given weather=storm, driver_fatigue=yes, congestion=high) | 0.8750 |

Q4a -> Q4b is explaining away: rush hour already explains the jam, so an event becomes less likely.
