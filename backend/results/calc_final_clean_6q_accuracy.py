import sys
sys.path.insert(0, 'src')
import numpy as np
from sklearn.metrics import accuracy_score
from sklearn.svm import SVC
from run_clean_6q_ibm_qsvc import prepare, N_QUBITS, RANDOM_STATE
from train_ncbi_qsvc_vqc import encode_statevectors, make_feature_map, quantum_kernel_matrix
_, _, Xtr, Xte, ytr, yte, idx = prepare()
z = np.load('results/ncbi_clean_6q_ibm_checkpoint.npz')
K = z['kernel']
assert np.isfinite(K).all()
assert np.array_equal(z['test_indices'], idx)
fmap = make_feature_map(N_QUBITS, reps=1)
states = encode_statevectors(Xtr, fmap)
model = SVC(kernel='precomputed', C=1.0, random_state=RANDOM_STATE).fit(quantum_kernel_matrix(states, states), ytr)
yh = (K @ model.dual_coef_[0] + model.intercept_[0] > 0).astype(int)
yc = SVC(kernel='rbf', C=1.0, random_state=RANDOM_STATE).fit(Xtr, ytr).predict(Xte[idx])
y = yte[idx]
print(f'IBM QSVC: {accuracy_score(y, yh):.4%} ({(yh == y).sum()}/{len(y)})')
print(f'Classical RBF SVM 6-PCA: {accuracy_score(y, yc):.4%} ({(yc == y).sum()}/{len(y)})')
print(f'Actual RU in checkpoint: {float(z["actual_ru"]):.6f}')
print(f'Finite kernel estimates: {int(np.isfinite(K).sum())}/{K.size}')
