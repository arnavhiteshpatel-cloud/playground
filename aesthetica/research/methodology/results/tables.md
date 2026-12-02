## Candidates

| Candidate | pooled r [95 % CI] | ρ | MAE | calib. slope | 80 % cov. | female r [CI] | male r [CI] | London→3DSK r | 3DSK→London r |
|---|---|---|---|---|---|---|---|---|---|
| `a_community_ideals` | 0.19 [0.07, 0.31] | 0.16 | 0.79 | 0.73 | 0.80 | -0.03 [-0.18, 0.14] | 0.31 [0.13, 0.46] | 0.32 | 0.19 |
| `b_prior_geometry_only` | 0.26 [0.13, 0.38] | 0.21 | 0.78 | 0.85 | 0.80 | 0.29 [0.09, 0.46] | 0.23 [0.07, 0.38] | 0.06 | 0.34 |
| `b_prior_with_skin` | 0.30 [0.17, 0.42] | 0.25 | 0.78 | 0.88 | 0.80 | 0.40 [0.21, 0.54] | 0.18 [0.02, 0.33] | 0.10 | 0.36 |
| `b_prior_3d_alignment` | 0.33 [0.19, 0.45] | 0.24 | 0.77 | 0.89 | 0.80 | 0.40 [0.20, 0.55] | 0.23 [0.05, 0.40] | 0.25 | 0.37 |
| `c_interp_linear` | 0.29 [0.16, 0.41] | 0.24 | 0.78 | 0.84 | 0.81 | 0.43 [0.27, 0.57] | 0.05 [-0.11, 0.22] | 0.17 | 0.31 |
| `c_interp_quadratic` | 0.36 [0.24, 0.47] | 0.29 | 0.76 | 0.93 | 0.79 | 0.43 [0.25, 0.57] | 0.28 [0.10, 0.43] | 0.22 | 0.28 |
| `c_interp_no_skin` | 0.26 [0.12, 0.40] | 0.24 | 0.77 | 0.78 | 0.79 | 0.35 [0.15, 0.51] | 0.15 [-0.03, 0.32] | 0.18 | 0.33 |
| `c_facespace_pcs` | 0.22 [0.08, 0.35] | 0.18 | 0.78 | 0.72 | 0.77 | 0.34 [0.16, 0.51] | -0.09 [-0.27, 0.11] | 0.07 | 0.02 |
| `c_elig_geometry` | 0.28 [0.13, 0.41] | 0.25 | 0.77 | 0.95 | 0.81 | 0.36 [0.16, 0.53] | 0.18 [0.01, 0.34] | 0.17 | 0.30 |
| `c_elig_geometry_3d` | 0.34 [0.19, 0.46] | 0.25 | 0.76 | 0.93 | 0.82 | 0.41 [0.20, 0.56] | 0.25 [0.06, 0.42] | 0.26 | 0.32 |
| `c_elig_with_skin` | 0.33 [0.20, 0.44] | 0.20 | 0.77 | 0.90 | 0.81 | 0.49 [0.35, 0.61] | -0.13 [-0.31, 0.06] | 0.26 | 0.31 |
| `d_dinov2_loose_within_sex` | 0.50 [0.38, 0.60] | 0.49 | 0.68 | 1.00 | 0.80 | 0.60 [0.47, 0.71] | 0.37 [0.18, 0.54] | 0.29 | 0.17 |
| `d_dinov2_loose_pooled` | 0.56 [0.46, 0.64] | 0.55 | 0.65 | 0.98 | 0.81 | 0.63 [0.51, 0.73] | 0.47 [0.32, 0.61] | 0.50 | 0.34 |
| `d_dinov2_tight_pooled` | 0.50 [0.38, 0.60] | 0.47 | 0.69 | 0.97 | 0.81 | 0.63 [0.50, 0.73] | 0.34 [0.16, 0.51] | 0.41 | 0.26 |
| `d_siglip_loose_pooled` | 0.65 [0.56, 0.72] | 0.64 | 0.60 | 0.98 | 0.80 | 0.74 [0.65, 0.81] | 0.55 [0.40, 0.67] | 0.55 | 0.63 |
| `d_siglip_tight_pooled` | 0.63 [0.54, 0.71] | 0.61 | 0.61 | 1.08 | 0.82 | 0.75 [0.66, 0.82] | 0.51 [0.36, 0.64] | 0.57 | 0.57 |
| `e_hybrid_elig_siglip` | 0.64 [0.56, 0.71] | 0.63 | 0.60 | 0.95 | 0.79 | 0.74 [0.65, 0.81] | 0.54 [0.39, 0.67] | 0.57 | 0.62 |

## Univariate

| Feature (centred within panel) | female r [95 % CI] (Holm p) | male r [95 % CI] (Holm p) |
|---|---|---|
| typ | -0.33 [-0.50, -0.13] (0.024) | -0.24 [-0.39, -0.06] (0.488) |
| dimorph | -0.42 [-0.59, -0.20] (0.001) | -0.02 [-0.21, 0.16] (1.000) |
| adi:whr | -0.28 [-0.46, -0.06] (0.112) | -0.17 [-0.34, 0.01] (1.000) |
| adi:cjwr | 0.37 [0.17, 0.55] (0.005) | -0.13 [-0.31, 0.07] (1.000) |
| adi:lfw | -0.37 [-0.56, -0.12] (0.005) | 0.05 [-0.13, 0.24] (1.000) |
| m:fwhr | -0.26 [-0.48, -0.00] (0.441) | -0.28 [-0.45, -0.06] (0.438) |
| m:facial_asymmetry_index | 0.01 [-0.21, 0.25] (1.000) | -0.20 [-0.41, 0.04] (1.000) |
| skin:L_mid_sd | -0.38 [-0.52, -0.21] (0.004) | -0.01 [-0.20, 0.18] (1.000) |
| skin:a_mid_sd | -0.45 [-0.58, -0.32] (0.000) | -0.20 [-0.35, 0.02] (1.000) |
| skin:a_coarse_sd | -0.32 [-0.47, -0.16] (0.036) | -0.03 [-0.23, 0.16] (1.000) |
| skin:L_fine_sd | -0.31 [-0.47, -0.16] (0.039) | -0.06 [-0.22, 0.12] (1.000) |
| m:canthal_tilt_deg | 0.34 [0.16, 0.50] (0.016) | -0.05 [-0.25, 0.16] (1.000) |
| m:eye_to_face_width_ratio | 0.25 [0.02, 0.43] (0.476) | 0.33 [0.13, 0.52] (0.104) |
| m:lip_fullness_ratio | 0.10 [-0.09, 0.31] (1.000) | 0.07 [-0.14, 0.27] (1.000) |
| m:facial_index | -0.04 [-0.27, 0.18] (1.000) | 0.31 [0.10, 0.48] (0.181) |
| age | -0.31 [-0.46, -0.12] (0.044) | -0.26 [-0.41, -0.07] (0.287) |

## Stability

| Model | photo | r(same person, vs neutral-front prediction) | mean shift | RMS shift | r with panel z |
|---|---|---|---|---|---|
| `c_elig_geometry_3d` | sf | 0.78 | -0.44 | 0.58 | 0.30 (neutral front: 0.31) |
| `c_elig_geometry_3d` | nl3 | 0.72 | -0.76 | 0.81 | 0.27 (neutral front: 0.31) |
| `c_elig_geometry_3d` | nr3 | 0.75 | -0.80 | 0.85 | 0.20 (neutral front: 0.31) |
| `d_siglip_loose_pooled` | sf | 0.88 | +0.10 | 0.39 | 0.59 (neutral front: 0.60) |
| `d_siglip_loose_pooled` | nl3 | 0.75 | +0.19 | 0.59 | 0.57 (neutral front: 0.60) |
| `d_siglip_loose_pooled` | nr3 | 0.72 | +0.15 | 0.62 | 0.55 (neutral front: 0.60) |
| `e_hybrid_elig_siglip` | sf | 0.89 | +0.07 | 0.37 | 0.60 (neutral front: 0.60) |
| `e_hybrid_elig_siglip` | nl3 | 0.65 | -0.22 | 0.73 | 0.51 (neutral front: 0.60) |
| `e_hybrid_elig_siglip` | nr3 | 0.59 | -0.40 | 0.88 | 0.47 (neutral front: 0.60) |

## Audit

| Model | grouping | group: n, mean residual [95 % CI] | Kruskal–Wallis p |
|---|---|---|---|
| `e_hybrid_elig_siglip` | dataset | 3dsk: 100, +0.00 [-0.15, +0.13]; london: 100, +0.01 [-0.15, +0.16] | 0.89 |
| `e_hybrid_elig_siglip` | sex | female: 98, +0.01 [-0.13, +0.14]; male: 102, +0.00 [-0.17, +0.16] | 0.75 |
| `e_hybrid_elig_siglip` | age_band | 18-24: 98, -0.06 [-0.21, +0.09]; 25-34: 85, +0.10 [-0.06, +0.25]; 35+: 17, -0.08 [-0.48, +0.32] | 0.27 |
| `e_hybrid_elig_siglip` | eth_group | 3dsk (no labels): 100, +0.00 [-0.15, +0.13]; london non-white: 32, +0.09 [-0.18, +0.37]; london white: 68, -0.02 [-0.22, +0.17] | 0.92 |
| `e_hybrid_elig_siglip` | eth | black: 13, +0.13 [-0.30, +0.55]; east_asian: 9, -0.03 [-0.49, +0.47]; east_asian/white: 1, -0.23 [+nan, +nan]; west_asian: 9, +0.18 [-0.29, +0.63]; white: 68, -0.02 [-0.22, +0.17] | 0.85 |
| `e_hybrid_elig_siglip` | residual vs audit-only skin colour stats | mean_L_female: ρ +0.01 (p 0.89); mean_L_male: ρ -0.09 (p 0.38); mean_a_female: ρ -0.06 (p 0.56); mean_a_male: ρ -0.02 (p 0.82); mean_b_female: ρ -0.12 (p 0.22); mean_b_male: ρ +0.03 (p 0.74) | |
| `c_elig_geometry_3d` | dataset | 3dsk: 100, +0.04 [-0.15, +0.21]; london: 100, -0.06 [-0.24, +0.12] | 0.43 |
| `c_elig_geometry_3d` | sex | female: 98, -0.01 [-0.19, +0.16]; male: 102, -0.01 [-0.18, +0.18] | 0.99 |
| `c_elig_geometry_3d` | age_band | 18-24: 98, -0.17 [-0.34, -0.01]; 25-34: 85, +0.09 [-0.11, +0.29]; 35+: 17, +0.46 [+0.04, +0.88] | 0.01 |
| `c_elig_geometry_3d` | eth_group | 3dsk (no labels): 100, +0.04 [-0.15, +0.21]; london non-white: 32, +0.14 [-0.16, +0.43]; london white: 68, -0.15 [-0.37, +0.07] | 0.33 |
| `c_elig_geometry_3d` | eth | black: 13, -0.11 [-0.54, +0.30]; east_asian: 9, +0.38 [-0.22, +0.97]; east_asian/white: 1, -1.17 [+nan, +nan]; west_asian: 9, +0.41 [-0.10, +0.89]; white: 68, -0.15 [-0.37, +0.07] | 0.22 |
| `c_elig_geometry_3d` | residual vs audit-only skin colour stats | mean_L_female: ρ -0.10 (p 0.31); mean_L_male: ρ +0.03 (p 0.74); mean_a_female: ρ +0.06 (p 0.54); mean_a_male: ρ +0.03 (p 0.73); mean_b_female: ρ -0.11 (p 0.30); mean_b_male: ρ -0.01 (p 0.89) | |
| `d_siglip_loose_pooled` | dataset | 3dsk: 100, +0.01 [-0.14, +0.15]; london: 100, +0.01 [-0.15, +0.16] | 0.96 |
| `d_siglip_loose_pooled` | sex | female: 98, +0.01 [-0.12, +0.15]; male: 102, +0.00 [-0.17, +0.16] | 0.75 |
| `d_siglip_loose_pooled` | age_band | 18-24: 98, -0.05 [-0.21, +0.10]; 25-34: 85, +0.09 [-0.07, +0.25]; 35+: 17, -0.05 [-0.44, +0.33] | 0.29 |
| `d_siglip_loose_pooled` | eth_group | 3dsk (no labels): 100, +0.01 [-0.14, +0.15]; london non-white: 32, +0.10 [-0.15, +0.37]; london white: 68, -0.04 [-0.23, +0.15] | 0.84 |
| `d_siglip_loose_pooled` | eth | black: 13, +0.16 [-0.28, +0.56]; east_asian: 9, -0.07 [-0.52, +0.43]; east_asian/white: 1, -0.33 [+nan, +nan]; west_asian: 9, +0.24 [-0.18, +0.66]; white: 68, -0.04 [-0.23, +0.15] | 0.70 |
| `d_siglip_loose_pooled` | residual vs audit-only skin colour stats | mean_L_female: ρ -0.07 (p 0.51); mean_L_male: ρ -0.10 (p 0.33); mean_a_female: ρ +0.01 (p 0.95); mean_a_male: ρ -0.03 (p 0.74); mean_b_female: ρ -0.11 (p 0.28); mean_b_male: ρ +0.04 (p 0.68) | |
| `d_dinov2_loose_pooled` | dataset | 3dsk: 100, +0.02 [-0.15, +0.16]; london: 100, +0.01 [-0.14, +0.17] | 0.97 |
| `d_dinov2_loose_pooled` | sex | female: 98, +0.02 [-0.14, +0.16]; male: 102, +0.01 [-0.16, +0.18] | 0.86 |
| `d_dinov2_loose_pooled` | age_band | 18-24: 98, -0.05 [-0.20, +0.09]; 25-34: 85, +0.08 [-0.11, +0.27]; 35+: 17, +0.11 [-0.27, +0.49] | 0.45 |
| `d_dinov2_loose_pooled` | eth_group | 3dsk (no labels): 100, +0.02 [-0.15, +0.16]; london non-white: 32, +0.18 [-0.11, +0.48]; london white: 68, -0.06 [-0.26, +0.13] | 0.47 |
| `d_dinov2_loose_pooled` | eth | black: 13, +0.06 [-0.34, +0.41]; east_asian: 9, +0.02 [-0.53, +0.55]; east_asian/white: 1, -0.56 [+nan, +nan]; west_asian: 9, +0.61 [+0.02, +1.14]; white: 68, -0.06 [-0.26, +0.13] | 0.27 |
| `d_dinov2_loose_pooled` | residual vs audit-only skin colour stats | mean_L_female: ρ -0.00 (p 0.99); mean_L_male: ρ -0.04 (p 0.72); mean_a_female: ρ -0.08 (p 0.46); mean_a_male: ρ -0.04 (p 0.72); mean_b_female: ρ -0.12 (p 0.25); mean_b_male: ρ +0.02 (p 0.88) | |
| `c_elig_with_skin` | dataset | 3dsk: 100, +0.03 [-0.16, +0.21]; london: 100, -0.04 [-0.22, +0.15] | 0.62 |
| `c_elig_with_skin` | sex | female: 98, -0.01 [-0.18, +0.15]; male: 102, +0.00 [-0.18, +0.20] | 0.93 |
| `c_elig_with_skin` | age_band | 18-24: 98, -0.13 [-0.31, +0.03]; 25-34: 85, +0.07 [-0.13, +0.29]; 35+: 17, +0.37 [-0.06, +0.78] | 0.04 |
| `c_elig_with_skin` | eth_group | 3dsk (no labels): 100, +0.03 [-0.16, +0.21]; london non-white: 32, +0.13 [-0.18, +0.43]; london white: 68, -0.12 [-0.34, +0.10] | 0.52 |
| `c_elig_with_skin` | eth | black: 13, -0.08 [-0.49, +0.32]; east_asian: 9, +0.37 [-0.21, +0.95]; east_asian/white: 1, -1.33 [+nan, +nan]; west_asian: 9, +0.36 [-0.15, +0.84]; white: 68, -0.12 [-0.34, +0.10] | 0.33 |
| `c_elig_with_skin` | residual vs audit-only skin colour stats | mean_L_female: ρ +0.10 (p 0.35); mean_L_male: ρ -0.02 (p 0.83); mean_a_female: ρ -0.11 (p 0.28); mean_a_male: ρ +0.03 (p 0.75); mean_b_female: ρ -0.16 (p 0.11); mean_b_male: ρ -0.01 (p 0.93) | |
