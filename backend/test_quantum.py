import os
from dotenv import load_dotenv
from qiskit_ibm_runtime import QiskitRuntimeService

load_dotenv()

service = QiskitRuntimeService(
    channel="ibm_quantum_platform",
    token=os.getenv("IBM_QUANTUM_API_KEY"),
    instance=os.getenv("IBM_QUANTUM_CRN")
)

for backend in service.backends():
    print(backend.name, backend.num_qubits)