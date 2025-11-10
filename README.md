# ns-3 PointToPoint lab

Detta förvar innehåller min ns-3 labbfil för PointToPoint-modellen.

## Fil
- `pointtopoint-test.cc`: Ett minimalt UDP Echo-exempel över en PointToPoint-länk. Koden sattes ursprungligen ihop i ns-3:s `scratch/` mapp.

## Simuleringskonfiguration
- Datahastighet: 5 Mbps
- Fördröjning (Delay): 2 ms
- Applikation: UDP Echo Client skickar 1 paket (1024 bytes) vid tid +2.0s till UDP Echo Server.
