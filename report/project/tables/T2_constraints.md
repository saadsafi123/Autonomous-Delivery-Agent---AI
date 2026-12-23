Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

**CSP constraints (variables X_p = (vehicle, slot); docs/project/task2_csp_model.md)**

| rule | meaning | formula | type | decidable on a partial assignment |
|---|---|---|---|---|
| a | time window | first_p <= slot_p <= last_p | unary | always (domain filter) |
| b | vehicle capability | class_p in capabilities(vehicle_p); cold chain -> V0 only | unary | always (domain filter) |
| c | capacity per trip | every trip (run of consecutive slots) of a vehicle holds <= 4 parcels | global / vehicle | always (a trip only grows) |
| d | travel time (slot / return deadline) | trip schedule with OEL leg times meets every slot deadline and the return deadline | global / trip | when no further parcel can join the trip (or it is full) |
| e | depot bays per slot | per slot: vehicles reloading at the depot <= 1 bay | global | uses that can no longer disappear |
| f | fuel twist: fuel (tank + stations) | every leg drivable on the 160 tank via stations, reserve kept, trips leave full | global / trip | as (d) |


