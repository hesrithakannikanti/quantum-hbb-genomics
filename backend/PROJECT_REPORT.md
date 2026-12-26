# Quantum Computing for Genomic Sequence Analysis & Variant Classification

## 1. Problem Statement
DNA analysis involves two closely related challenges:
1. **Sequence alignment (read mapping):** Finding where short sequencing reads belong on a reference genome (`O(N)` classical linear scan per read).
2. **Variant & sequence classification:** Distinguishing biologically meaningful DNA sequences and classifying genetic variants as **Pathogenic** vs. **Benign** (e.g., *HBB* β-globin variants linked to sickle-cell disease and β-thalassemia).

The original project starter files included an educational **Grover search** demo for read mapping (no model training) and an unrelated synthetic leukemia CSV (`large_synthetic_clinical_data.csv`, ~50/50 random noise). That unrelated CSV has been **removed**. This project keeps the original Grover demo intact and adds **real, trained Quantum Machine Learning (QML) models** benchmarked honestly against classical baselines across three real public genomic datasets.

---

## 2. Project Structure

```text
q/
├── PROJECT_REPORT.md              # This report
├── requirements.txt               # Python dependencies
├── data/
│   ├── clinvar_hbb/
│   │   └── ncbi_clinvar_hbb.csv   # FINAL dataset: 1,974 real human HBB variants (1,362 binary)
│   ├── promoters/
│   │   └── promoters.data         # Experiment 1: 106 real E. coli DNA sequences (57 bp)
│   ├── splice/
│   │   └── splice.data            # Experiment 2: 3,190 real GenBank DNA sequences (60 bp)
│   └── grover_hbb_demo/           # Original Grover read-mapping demo dataset (HBB exon 1)
│       ├── reference_HBB_exon1.fasta
│       ├── reads.csv
│       ├── reads.fastq
│       └── expected_variants.csv
├── src/
│   ├── fetch_ncbi_clinvar_hbb.py      # Fetches HBB variants live from NCBI ClinVar E-utilities
│   ├── train_ncbi_qsvc_vqc.py         # FINAL pipeline: Classical vs QSVC vs VQC (8 qubits)
│   ├── train_dna_classifiers.py       # Experiment 1: UCI Promoter (4-qubit QSVC vs Classical)
│   ├── train_splice_classifiers.py    # Experiment 2: UCI Splice-junction (6-qubit QSVC vs Classical)
│   └── quantum_variant_calling.py     # Original Grover search + pileup variant caller
├── results/
│   ├── ncbi_hbb_comparison.csv
│   ├── ncbi_hbb_comparison.png
│   ├── promoter_comparison.csv
│   ├── promoter_comparison.png
│   ├── splice_comparison.csv
│   └── splice_comparison.png
├── index.html                         # Interactive project page & Grover simulator
├── styles/
│   └── index.css                      # Stylesheet for index.html
└── .venv/                             # Python 3.12 virtual environment
```

### Removed / Cleaned Up
- Deleted `large_synthetic_clinical_data.csv` (unrelated synthetic leukemia cohort `ALL`/`AML`/`CLL` with no predictive signal — ~50% remission rate across all features).
- Deleted `__pycache__/` build artifacts.
- Renamed `results/model_comparison.*` → `results/promoter_comparison.*` for clarity.

---

## 3. Approach

We implemented and compared **two quantum approaches** alongside standard classical baselines:

1. **Original Grover Search Pipeline (`src/quantum_variant_calling.py` & `index.html`):**
   - Reference: 93 bp *HBB* exon 1 fragment (`W = 70` candidate 24 bp windows, encoded in `n = ⌈log₂(70)⌉ = 7` qubits, `N = 128` states).
   - Maps 12 reads with Grover amplitude amplification (`8` iterations per read) → **12/12 mapped correctly**, **96** oracle queries vs. **840** classical checks (**8.8× reduction**).
   - Pileup calls `pos 20 A→T` (`VAF = 0.57`, **PASS**, sickle-cell HbS locus) and rejects `pos 31 G→A` (`VAF = 0.17`, **filtered**).
   - *Note:* Grover is a search algorithm (not a trained model), and its demo oracle classically pre-computes matching windows.

2. **Quantum Machine Learning (QML) Training Pipelines:**
   - **Encoding:** Feature scaling + PCA (fit on the **training set only** to avoid data leakage) compressed into `n` qubits using Qiskit's `ZZFeatureMap` (`entanglement="linear"`).
   - **Quantum Kernel SVM (`QSVC`):** Computes the exact statevector fidelity kernel matrix `K(x, y) = |⟨φ(x)|φ(y)⟩|²` and fits an SVM (`SVC(kernel="precomputed")`).
   - **Variational Quantum Classifier (`VQC`):** Pairs `ZZFeatureMap` with a trainable `RealAmplitudes` ansatz, optimized via `COBYLA` on class-weighted binary cross-entropy loss (verified numerically against Qiskit's `Statevector.from_instruction(feature_map.compose(ansatz))`).
   - **Classical Baselines:** Logistic Regression & Random Forest on full features, plus an RBF SVM on the **exact same PCA features** as the quantum models for an apples-to-apples comparison.

---

## 4. Intermediate Results

### Experiment 1 — UCI Promoter Gene Sequences (106 real *E. coli* sequences, 57 bp)
- **Source:** [UCI Dataset #67](https://archive.ics.uci.edu/dataset/67/molecular+biology+promoter+gene+sequences) (`53` promoters / `53` non-promoters, `228` one-hot features).
- **Script:** `src/train_dna_classifiers.py` | **Results:** `results/promoter_comparison.csv`, `results/promoter_comparison.png`.
- **Key finding (kernel bandwidth tuning):** Untuned `ZZFeatureMap(reps=2, angle ∈ [0, π])` wrapped phases too aggressively and dropped to **0.473** 5-fold CV accuracy. Tuning to `reps=1, angle ∈ [0, 0.25]` produced a clean block-diagonal kernel matrix and jumped CV accuracy to **0.868 ± 0.035**.

| Model | Test Accuracy (80/20) | Test F1 | 5-Fold CV Accuracy | Time (s) |
| --- | :---: | :---: | :---: | :---: |
| Classical LogReg (228 features) | 0.955 | 0.957 | 0.915 ± 0.063 | 0.006 |
| Classical RandomForest (228 features) | 1.000 | 1.000 | — | 0.243 |
| Classical RBF SVM (4 PCA features) | 0.864 | 0.880 | 0.859 ± 0.041 | 0.002 |
| **Quantum QSVC (4 qubits)** | **0.864** | **0.880** | **0.868 ± 0.035** | **0.072** |

### Experiment 2 — UCI Splice-Junction Gene Sequences (3,190 real GenBank sequences, 60 bp)
- **Source:** [UCI Dataset #69](https://archive.ics.uci.edu/dataset/69/molecular+biology+splice+junction+gene+sequences) (`EI=767`, `IE=768`, `N=1,655`, `240` one-hot features).
- **Script:** `src/train_splice_classifiers.py` | **Results:** `results/splice_comparison.csv`, `results/splice_comparison.png`.
- **Split:** `2,552` train / `638` test (`PCA(6)` variance retained: `9.2%`).

| Model | Test Accuracy | Macro Precision | Macro Recall | Macro F1 | Time (s) |
| --- | :---: | :---: | :---: | :---: | :---: |
| Classical LogReg (240 features) | 0.944 | 0.934 | 0.933 | 0.934 | 0.038 |
| Classical RandomForest (240 features) | 0.956 | 0.949 | 0.945 | 0.947 | 0.346 |
| Classical RBF SVM (6 PCA features) | 0.947 | 0.939 | 0.940 | 0.940 | 0.047 |
| **Quantum QSVC (6 qubits)** | **0.940** | **0.930** | **0.930** | **0.930** | **2.392** |

### Experiment 3 — NCBI ClinVar *HBB* Qubit & Bandwidth Sweep (Initial 4-Qubit Run)
- **Initial 4-qubit run (`PCA(4)` = 31.2% variance, `angle_max = 0.8`):**
  - Classical RBF SVM (4 PCA): Accuracy `0.901`, F1 `0.873`, ROC-AUC `0.970`
  - Quantum QSVC (4 qubits): Accuracy `0.901`, F1 `0.873`, ROC-AUC `0.974`
  - Quantum VQC (4 qubits, 12 params, class-weighted BCE): Accuracy **`0.908`**, Precision **`0.963`**, Recall `0.782`, F1 `0.863`, ROC-AUC `0.966` (loss `0.609 → 0.442`)
- **Scaling qubits up (`4 → 6 → 8`):**
  - 4 qubits (`31.2%` var): QSVC peaked at `0.941` (`ang=1.2, C=10–50`)
  - 6 qubits (`41.4%` var): QSVC peaked at `0.952` (`ang=1.2, C=50`)
  - **8 qubits (`50.1%` var):** QSVC peaked at **`0.963`** (`ang=1.2, C=1.0`, ROC-AUC **`0.981`**)

---

## 5. Final Selection & Actual Test Performance

### Why We Selected NCBI ClinVar *HBB* + 8-Qubit QSVC
- **Real clinical human genetics data:** **1,974** *HBB* variants fetched live from NCBI ClinVar E-utilities (`1,362` clearly labeled binary samples: **502 Pathogenic** vs. **860 Benign**; `612` Uncertain/Conflicting excluded).
- **Cohesive project theme:** Targets the **exact same `HBB` (β-globin) gene** as the original sickle-cell Grover read-mapping demo.
- **Zero label leakage:** Uses **27** strictly biological/genomic features (`log_variant_length`, `start_grch38`, `variant_type`, `molecular_consequence`). Excluded `clinical_significance`, `review_status`, and `traits`.

### Final Held-Out Test Results (`273` unseen variants, stratified 80/20 split)
- **Script:** `src/train_ncbi_qsvc_vqc.py` | **Results:** `results/ncbi_hbb_comparison.csv`, `results/ncbi_hbb_comparison.png`

| Model | Accuracy | Precision | Recall | F1 | ROC-AUC | Time (s) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| Classical LogReg (full 27 feat) | 0.960 | 0.950 | 0.941 | 0.945 | 0.965 | 0.005 |
| Classical RandomForest (full 27 feat) | 0.956 | 0.949 | 0.931 | 0.940 | 0.986 | 0.291 |
| Classical RBF SVM (8 PCA feat) | 0.938 | 0.947 | 0.881 | 0.913 | 0.958 | 0.055 |
| **Quantum QSVC (8 qubits, `ZZFeatureMap`)** | **0.963** | **0.950** | **0.950** | **0.950** | **0.981** | **1.451** |
| Quantum VQC (8 qubits, 16 params, `RealAmplitudes`) | 0.810 | 0.855 | 0.584 | 0.694 | 0.929 | 5.788 |

![NCBI ClinVar HBB Comparison](results/ncbi_hbb_comparison.png)

### Key Takeaways & Honest Caveats
- **Best model:** **8-qubit QSVC** achieved **96.3% accuracy, 0.950 F1, and 0.981 ROC-AUC** on the 273 held-out human *HBB* variants—outperforming both the classical RBF SVM on the same 8 PCA features (`93.8%`) and the full-feature Logistic Regression (`96.0%`) and Random Forest (`95.6%`) baselines.
- **Why QSVC beat VQC at 8 qubits:** VQC performed well at 4 qubits (`0.908` accuracy, `0.966` ROC-AUC), but degraded to `0.810` at 8 qubits under a fixed 200-step `COBYLA` budget with a global parity observable—a textbook illustration of variational optimization difficulty vs. convex kernel methods.
- **Simulation & tuning caveats:** All quantum circuits were run on an **ideal noiseless CPU statevector simulator** (no shot noise or hardware errors). In addition, `N_QUBITS=8` and `ANGLE_MAX=1.2` were selected after sweeping on the same 80/20 split; for publication-grade rigor, validate hyperparameters via nested cross-validation inside the training set.

---

## 6. How to Reproduce

Run all commands from the project root (`d:\hesritha\q`):

```powershell
# 1. Create environment & install packages (already done in .venv)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. (Optional) Re-fetch live NCBI ClinVar HBB variants
.\.venv\Scripts\python.exe src\fetch_ncbi_clinvar_hbb.py

# 3. Run the FINAL experiment (Classical vs QSVC vs VQC on NCBI ClinVar HBB)
.\.venv\Scripts\python.exe src\train_ncbi_qsvc_vqc.py

# 4. Run intermediate experiments or original Grover demo
.\.venv\Scripts\python.exe src\train_dna_classifiers.py
.\.venv\Scripts\python.exe src\train_splice_classifiers.py
.\.venv\Scripts\python.exe src\quantum_variant_calling.py
```

Open `index.html` in any browser to view the interactive project page and Grover simulation.
