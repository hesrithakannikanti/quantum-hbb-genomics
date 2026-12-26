
import os
from dotenv import load_dotenv
from qiskit.quantum_info import Statevector
from qiskit.transpiler.preset_passmanagers import (
    generate_preset_pass_manager
)
from qiskit_ibm_runtime import (
    QiskitRuntimeService,
    SamplerV2
)

from quantum_variant_calling import (
    make_reads,
    matching_windows,
    grover_circuit
)

load_dotenv()

# Configuration
NQ = 4
SHOTS = 1024
WINDOWS = 2 ** NQ

# Select first DNA read
read, true_start = make_reads()[0]

# Restrict search to eight candidate positions
marked = [
    pos for pos in matching_windows(read)
    if 0 <= pos < WINDOWS
]

if not marked:
    raise SystemExit("No matching window in search region.")

qc, iterations = grover_circuit(marked, NQ)

# Ideal simulator
state = Statevector.from_instruction(
    qc.remove_final_measurements(inplace=False)
)

expected = format(true_start, f"0{NQ}b")
ideal_probability = state.probabilities_dict().get(
    expected, 0
)

# IBM Quantum connection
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

isa_circuit = pm.run(qc)

print("Backend:", backend.name)
print("DNA read:", read)
print("Qubits:", NQ)
print("Candidate positions:", WINDOWS)
print("Grover iterations:", iterations)
print("Circuit depth:", isa_circuit.depth())
print(f"Ideal success: {ideal_probability:.2%}")

if input("Submit quantum job? (y/n): ").lower() != "y":
    raise SystemExit("Cancelled")

sampler = SamplerV2(mode=backend)
job = sampler.run([isa_circuit], shots=SHOTS)

print("Job ID:", job.job_id())
print("Waiting for results...")

result = job.result()
counts = result[0].data.c.get_counts()

position = int(max(counts, key=counts.get), 2)
success = counts.get(expected, 0) / SHOTS

print("\n--- Results ---")
print("Expected position:", true_start + 1)
print("Predicted position:", position + 1)
print(f"Ideal success: {ideal_probability:.2%}")
print(f"Hardware success: {success:.2%}")
print(f"Random baseline: {1 / WINDOWS:.2%}")
print("Correct mapping:", position == true_start)
print("Measurement counts:", counts)
