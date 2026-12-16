# Price-controlled heating: heat pump or district heating

Version 0.5.40 can choose, every 15 minutes, whether an air-to-air heat pump or
district heating should carry the heating. It compares what one kWh of heat
costs from each source and controls the heat pump's `climate` entity and the
district heating schedule `select` (for example Netatmo's home schedule).
Nothing here talks to the Pixii Gateway.

| Part | What it does | How |
| --- | --- | --- |
| Heat pump | Heats at the setpoint for the time of day while it is the cheaper source, otherwise off | `climate.set_temperature` (`hvac_mode: heat`), `climate.turn_off` |
| District heating schedule | Mild schedule (radiators lower) while the heat pump is cheaper, cold schedule when district heating is cheaper for most of the next 3 hours (or as a comfort guard) | `select.select_option` |
| Preheating (optional) | Raises the heat pump 1 °C before an expensive spell | setpoint + *Preheat degrees* |
| Battery electricity (optional) | During a planned price-optimization discharge, values electricity at that discharge's charge price | price used in the comparison |
| Load balancing (optional) | Does not start the heat pump with less than 7 A left to the main fuse; turns it off for 15 min if a phase goes over | `climate.turn_off` |

All switches are off after installation.

## The comparison

* District heating per kWh of heat = price excl. VAT per MWh / 1000 × (1 + VAT).
  831.20 kr/MWh + 25 % = 1.039 kr/kWh.
* Electricity per kWh = price sensor (with VAT, if the sensor includes it) +
  (grid fee + energy tax + supplier markup) × (1 + VAT).
  With 0.20 + 0.36 kr and 25 % that is spot + 0.70 kr.
* Heat pump per kWh of heat = electricity / (COP at the outdoor temperature ×
  realism factor).

The heat pump is used when it is cheaper by at least *Minimum advantage to
switch heat source* (0.05 kr), and kept until it is more expensive by the same
amount, so it does not flip at the break-even point.

### COP curve

The default curve is the Mitsubishi MSZ-FH35VE / MUZ-FH35VEHZ (Hyper Heating),
from the manufacturer's certified EN 14825 data: +7 °C 5.0 (4.0 kW / 0.80 kW),
+2 °C 4.6, −7 °C 3.0, −10 °C 2.1 at full 4.0 kW. Below −10 °C nothing is
published, so −15, −20 and −25 °C (2.0, 1.8, 1.6) are conservative estimates.
Defrosting is part of the standard's measurement. Change the curve under
**Configure → Heating** as `outdoor °C:COP` pairs.

The *COP realism factor* (85 %) lowers the curve because an IR-controlled unit
often runs at a high setpoint without feedback.

| Outdoor | COP | Break-even price, data | With 85 % |
| --- | --- | --- | --- |
| +7 °C | 5.0 | 4.50 kr | 3.72 kr |
| +2 °C | 4.6 | 4.08 kr | 3.36 kr |
| 0 °C | 4.2 | 3.71 kr | 3.05 kr |
| −3 °C | 3.7 | 3.16 kr | 2.58 kr |
| −7 °C | 3.0 | 2.42 kr | 1.95 kr |
| −10 °C | 2.1 | 1.48 kr | 1.15 kr |

The sensor *Heat pump break-even price* shows the value for the current outdoor
temperature.

## Rules and defaults

The defaults copy the automations this was built from:

| Setting | Default |
| --- | --- |
| Heat pump cold setpoints below outdoor | 0 °C: the heat pump uses its cold setpoints below this; the radiator schedule follows price only |
| Heat pump, mild schedule | day 22 °C from 07:00, night 18 °C from 21:00 |
| Heat pump, cold schedule | morning 25 °C from 06:00, day 24 °C from 07:00, night 19 °C from 21:00 |
| Heat pump heating off / on | above 12 °C / below 10 °C outdoor |
| Summer (1 April – 30 September) | `No Heating` above 25 °C indoor, back below 20 °C |
| Lowest indoor temperature | 19.5 °C: always the cold schedule |
| Heat pump capacity limit | −15 °C: always the cold schedule |
| Minimum time between heat pump off/on | 30 min |
| Minimum time between schedule changes | 120 min |
| Pause after a manual change | 3 h |

The radiator schedule follows only which source is cheaper, plus the two
comfort guards (lowest indoor temperature and the heat pump's capacity limit).
Since 0.5.43 cold weather alone no longer selects the cold schedule: on
14-15 Dec 2026 the radiators then heated beside the cheaper heat pump all night.
The heat pump's cold setpoints are used when it is cold outdoors or indoors; a
change to the cold schedule only because district heating is cheaper soon keeps
the mild setpoints. A heat pump in cooling, dry or fan mode is never touched.

## Configure

Open **Configure → Heating** and choose:

| Field | Example |
| --- | --- |
| Heat pump (climate) | `climate.ac_comedor` |
| District heating schedule (select) | `select.tallen` |
| Indoor temperature | `sensor.inne_temperature` |
| Outdoor temperature (sensor or weather) | `weather.forecast_home` |
| Weather forecast | `weather.forecast_home` (hourly forecast via `weather.get_forecasts`) |
| Electricity price sensor | empty = the price optimization's price |
| Cold / mild / summer schedule names | `Standard`, `Svalt`, `No Heating` |
| Price sensor includes VAT | on for a Nord Pool sensor with VAT |

The numbers and switches are on the device **Heating** under the Pixii Gateway.

## Shadow mode first

1. Turn on **Price-controlled heating**. The controller now computes, shows
   its choice on the sensor **Heating control** (state *Shadow mode*) and
   writes to the logbook what it would have done, for example *Skuggläge:
   skulle sätta värmepumpen till värme 22 °C*, with the reason under *What
   happened*.
2. When you agree with it, turn off your own heating automations, otherwise
   they fight. Then turn on **Let heating control act**.
3. If someone changes the heat pump or the schedule (an app, a dashboard or an
   automation), the controller leaves that device alone for *Pause after
   manual change* and logs it. The cold-schedule comfort guard still applies.

## Sensor attributes

`cheapest_source`, `cop`, `electricity_price`, `heat_pump_cost_per_kwh_heat`,
`district_heating_cost_per_kwh_heat`, `break_even_price`, `wanted_heat_pump`,
`heat_pump_reason`, `wanted_schedule`, `schedule_reason`, `preheating`,
`phase_headroom_a`, `plan` (blocks of cheapest source for the next 36 h),
`slots` and `recent_actions`.

## Ideas from other projects

EMHASS (thermal model with COP over outdoor temperature), PumpSteer and
peaqhvac (price ranking and preheating) and TrueTemp (observe before acting)
inspired parts of this. No code was taken from them.
