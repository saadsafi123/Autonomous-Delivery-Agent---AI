**Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)**

Cost-map build time, median of repeated runs (IQR = spread), ms.

| grid | cells | loop ms (IQR) | vectorised ms (IQR) | speed-up (median) | speed-up range |
|---|---|---|---|---|---|
| 34x34 (real) | 1156 | 0.428 (0.249) | 0.0358 (0.0095) | 12x | 8-32 |
| 64x64 | 4096 | 1.892 (0.607) | 0.0641 (0.0173) | 30x | 15-55 |
| 128x128 | 16384 | 6.182 (2.202) | 0.2196 (0.0584) | 28x | 20-63 |
| 256x256 | 65536 | 22.130 (2.550) | 1.3831 (0.1969) | 16x | 11-21 |
| 512x512 | 262144 | 94.723 (5.817) | 4.4985 (0.8992) | 21x | 16-25 |
| 1024x1024 | 1048576 | 360.465 (42.416) | 20.2962 (1.3322) | 18x | 15-23 |
