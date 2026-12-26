
import os
import numpy as np
import pandas as pd

from dotenv import load_dotenv
from scipy.optimize import minimize
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler, MinMaxScaler
from sklearn.decomposition import PCA

from qiskit.quantum_info import Statevector, Operator
from qiskit.transpiler.preset_passmanagers import (
    generate_preset_pass_manager
)
from qiskit_ibm_runtime import (
    QiskitRuntimeService,
    SamplerV2
)

from train_ncbi_qsvc_vqc import (
    load_clinvar_hbb,
    make_feature_map,
    make_ansatz,
    encode_statevectors,
    DATA_PATH
)

load_dotenv()

# Configuration
N_QUBITS = 4
SHOTS = 1024
RANDOM_STATE = 42
SAMPLES_PER_CLASS = 5

rng = np.random.default_rng(RANDOM_STATE)

# 1. Load real ClinVar dataset
X_df, y, _ = load_clinvar_hbb(DATA_PATH)
X = X_df.to_numpy(dtype=float)

X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=0.2,
    stratify=y,
    random_state=RANDOM_STATE
)

print("Training samples:", len(y_train))
print("Testing samples:", len(y_test))

# 2. Preprocessing
scaler = StandardScaler()
pca = PCA(
    n_components=N_QUBITS,
    random_state=RANDOM_STATE
)
angle_scaler = MinMaxScaler(
    feature_range=(0, 0.8)
)

X_train = scaler.fit_transform(X_train)
X_test = scaler.transform(X_test)

X_train = pca.fit_transform(X_train)
X_test = pca.transform(X_test)

X_train = angle_scaler.fit_transform(X_train)
X_test = angle_scaler.transform(X_test)

# 3. Quantum circuits
feature_map = make_feature_map(N_QUBITS, reps=1)
ansatz = make_ansatz(N_QUBITS, reps=1)

theta_params = list(ansatz.parameters)

parity_mask = np.array([
    bin(i).count("1") % 2
    for i in range(2 ** N_QUBITS)
])

# 4. Local simulator training
print("\nEncoding training samples locally...")

states_train = encode_statevectors(
    X_train, feature_map
)

initial_theta = rng.uniform(
    -np.pi, np.pi, len(theta_params)
)

weights = np.where(
    y_train == 1,
    len(y_train) / (2 * y_train.sum()),
    len(y_train) / (2 * (y_train == 0).sum())
)

def objective(theta):
    bound = ansatz.assign_parameters(
        dict(zip(theta_params, theta))
    )

    U = Operator(bound).data
    evolved = states_train @ U.T

    probs = (np.abs(evolved) ** 2) @ parity_mask
    probs = np.clip(probs, 1e-6, 1 - 1e-6)

    loss = -np.mean(
        weights * (
            y_train * np.log(probs)
            + (1 - y_train) * np.log(1 - probs)
        )
    )

    return float(loss)

print("Training VQC locally...")

optimization = minimize(
    objective,
    initial_theta,
    method="COBYLA",
    options={
        "maxiter": 200,
        "rhobeg": 0.5
    }
)

trained_ansatz = ansatz.assign_parameters(
    dict(zip(theta_params, optimization.x))
)

print("Final training loss:", optimization.fun)

# 5. Select ten held-out variants
benign_indices = rng.choice(
    np.where(y_test == 0)[0],
    SAMPLES_PER_CLASS,
    replace=False
)

pathogenic_indices = rng.choice(
    np.where(y_test == 1)[0],
    SAMPLES_PER_CLASS,
    replace=False
)

indices = np.concatenate([
    benign_indices,
    pathogenic_indices
])

circuits = []
ideal_probs = []

for i in indices:
    encoded = feature_map.assign_parameters(
        dict(zip(feature_map.parameters, X_test[i]))
    )

    qc = encoded.compose(trained_ansatz)

    state = Statevector.from_instruction(qc)
    probability = state.probabilities() @ parity_mask

    ideal_probs.append(float(probability))

    qc.measure_all()
    circuits.append(qc)

actual = y_test[indices]
ideal_preds = (
    np.array(ideal_probs) >= 0.5
).astype(int)

print("\nSimulator sample accuracy:",
      np.mean(ideal_preds == actual))

# 6. Connect to IBM Quantum
service = QiskitRuntimeService(
    channel="ibm_quantum_platform",
    token=os.getenv("IBM_QUANTUM_API_KEY"),
    instance=os.getenv("IBM_QUANTUM_CRN")
)

backend = service.backend("ibm_fez")

pm = generate_preset_pass_manager(
    backend=backend,
    optimization_level=3
)

isa_circuits = [
    pm.run(qc) for qc in circuits
]

print("\nBackend:", backend.name)
print("Qubits:", N_QUBITS)
print("Variants:", len(circuits))
print("Shots per variant:", SHOTS)
print("Circuit depths:",
      [qc.depth() for qc in isa_circuits])

# 7. Confirm before consuming resources
if input("\nSubmit quantum job? (y/n): ").strip().lower() != "y":
    raise SystemExit("Cancelled")

sampler = SamplerV2(mode=backend)

job = sampler.run(
    isa_circuits,
    shots=SHOTS
)

print("Job ID:", job.job_id())
print("Waiting for results...")

result = job.result()

# 8. Compare hardware and simulator
rows = []

for j, i in enumerate(indices):

    counts = result[j].data.meas.get_counts()

    odd_counts = sum(
        count
        for bits, count in counts.items()
        if bits.count("1") % 2 == 1
    )

    hardware_prob = odd_counts / sum(counts.values())
    hardware_pred = int(hardware_prob >= 0.5)

    rows.append({
        "Test_Index": int(i),
        "Actual": int(y_test[i]),
        "Simulator_Probability": ideal_probs[j],
        "Hardware_Probability": hardware_prob,
        "Simulator_Prediction": int(ideal_preds[j]),
        "Hardware_Prediction": hardware_pred,
        "Correct": hardware_pred == y_test[i],
        "Circuit_Depth": isa_circuits[j].depth(),
        "Job_ID": job.job_id()
    })

df = pd.DataFrame(rows)

print("\n--- Hardware Results ---")
print(df.to_string(index=False))

print("\nSimulator sample accuracy:",
      np.mean(ideal_preds == actual))

print("Hardware sample accuracy:",
      df["Correct"].mean())

os.makedirs("results", exist_ok=True)

df.to_csv(
    "results/ncbi_vqc_ibm_results.csv",
    index=False
)

print("\nResults saved successfully.")
