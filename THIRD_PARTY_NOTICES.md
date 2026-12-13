# Third-party software and materials

No third-party source code is copied into this repository. It uses the following packages as installed dependencies, each under its own licence. Versions are those used for the final numbers; licences were read from the installed package metadata on 2026-12-13.

| Package | Version | Licence | Used for |
|---|---|---|---|
| NumPy | 1.26.4 | BSD-3-Clause | numerics |
| SciPy | 1.17.1 | BSD-3-Clause | optimisation, statistics |
| pandas | 2.3.3 | BSD-3-Clause | tables |
| Matplotlib | 3.10.9 | Matplotlib licence (PSF-based) | figures |
| pytest | 9.2.0 | MIT | tests |
| pyserial | 3.5 | BSD-3-Clause | serial port (hardware scripts) |
| DYNAMIXEL SDK (`dynamixel-sdk`) | 4.1.0 | Apache-2.0 | servo communication (hardware scripts only) |
| MuJoCo | 4.1.0 | Apache-2.0 | optional abstract hinge simulation |
| imageio | 2.38.2 | BSD-2-Clause | optional animation export |

## Not included

- **ROBOTIS original files** (R+ Task `.tsk3`, motion `.mtn3`, firmware and anything derived from them) are not part of this repository, because their redistribution is subject to the manufacturer's terms.
- **Product names:** ROBOTIS, DYNAMIXEL, MAX-E1, CM-550 and XL430 are names of ROBOTIS Co., Ltd.; they are used only to identify the hardware.
- **Reference documents:** register addresses and limits were taken from the public ROBOTIS e-manual, which is cited, not copied.

## Fonts in the PDFs

The PDFs embed subsets of standard fonts (TeX Gyre/newtx Times-like fonts, and Times New Roman in the Matplotlib figures), as is usual for PDF distribution.
