"""stlmark: PQC + Tardos traitor-tracing watermarking for binary STL files.

Research prototype. Layers:
  1. Tardos collusion-resistant fingerprinting (tardos.py)
  2. Post-quantum signature binding codeword -> recipient (pqc.py)
  3. Distortion-free embedding via cyclic vertex rotation (embed.py)
"""
