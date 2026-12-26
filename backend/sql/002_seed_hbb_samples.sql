-- Quantum HBB Genomics — Seed HBB Test Samples
-- All 29 held-out NCBI ClinVar HBB variants (17 Pathogenic, 12 Benign)
-- that were classified correctly by ALL 3 methods in the cleaned 6-qubit run:
--   Classical RBF SVM (6 PCA) | Simulated/Ideal QSVC (6q) | IBM QSVC hardware (6q).
-- Idempotent: safe to re-run (upserts on clinvar_id).

insert into public.hbb_samples (
  clinvar_id, variation_name, variant_type, chromosome,
  start_grch38, stop_grch38, variant_length, molecular_consequence,
  traits, review_status, ground_truth_label, test_index,
  classical_prediction, quantum_sim_prediction, quantum_hw_prediction,
  classical_correct, quantum_sim_correct, quantum_hw_correct, is_featured
) values
  (1134251, 'NM_000518.5(HBB):c.316-332C>T', 'single nucleotide variant', '11', 5226058, 5226058, 1, 'intron variant', 'not provided', 'criteria provided, single submitter', 'Benign', 121, 'Benign', 'Benign', 'Benign', true, true, true, true),
  (2709663, 'NM_000518.5(HBB):c.315+243A>T', 'single nucleotide variant', '11', 5226334, 5226334, 1, 'intron variant', 'not provided', 'criteria provided, single submitter', 'Benign', 43, 'Benign', 'Benign', 'Benign', true, true, true, true),
  (1553442, 'NM_000518.5(HBB):c.316-154G>A', 'single nucleotide variant', '11', 5225880, 5225880, 1, 'intron variant', 'not provided', 'criteria provided, single submitter', 'Benign', 100, 'Benign', 'Benign', 'Benign', true, true, true, true),
  (632854, 'NM_000518.5(HBB):c.93-21_96del', 'Deletion', '11', 5226796, 5226820, 25, 'splice acceptor variant', 'Beta thalassemia', 'criteria provided, single submitter', 'Pathogenic', 204, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (766084, 'NM_000518.5(HBB):c.315+198del', 'Deletion', '11', 5226379, 5226379, 1, 'intron variant', 'not provided', 'criteria provided, single submitter', 'Benign', 198, 'Benign', 'Benign', 'Benign', true, true, true, true),
  (869295, 'NM_000518.5(HBB):c.125dup (p.Phe43fs)', 'Duplication', '11', 5226766, 5226767, 2, 'frameshift variant', 'Beta thalassemia', 'no assertion criteria provided', 'Pathogenic', 172, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (15494, 'NM_000518.4(HBB):c.277C>A (p.His93Asn)', 'single nucleotide variant', '11', 5226615, 5226615, 1, 'missense variant', 'Hemoglobinopathy', 'no assertion criteria provided', 'Pathogenic', 243, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (869342, 'NM_000518.5(HBB):c.150del (p.Thr51fs)', 'Deletion', '11', 5226742, 5226742, 1, 'frameshift variant', 'Beta thalassemia', 'no assertion criteria provided', 'Pathogenic', 162, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (2706270, 'NM_000518.5(HBB):c.316-176T>G', 'single nucleotide variant', '11', 5225902, 5225902, 1, 'intron variant', 'not provided', 'criteria provided, single submitter', 'Benign', 45, 'Benign', 'Benign', 'Benign', true, true, true, true),
  (1159671, 'NM_000518.5(HBB):c.316-359A>G', 'single nucleotide variant', '11', 5226085, 5226085, 1, 'intron variant', 'not provided', 'criteria provided, single submitter', 'Benign', 110, 'Benign', 'Benign', 'Benign', true, true, true, true),
  (869309, 'NM_000518.5(HBB):c.272_295dup (p.Glu91_His98dup)', 'Duplication', '11', 5226596, 5226597, 2, 'inframe_insertion', 'Beta thalassemia', 'no assertion criteria provided', 'Pathogenic', 167, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (38650, 'NM_000518.5(HBB):c.79G>T (p.Glu27Ter)', 'single nucleotide variant', '11', 5226943, 5226943, 1, 'nonsense', 'Hemoglobinopathy;not provided;Beta thalassemia', 'criteria provided, multiple submitters, no conflicts', 'Pathogenic', 230, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (441904, 'GRCh37/hg19 11p15.5-q25(chr11:230616-134938470)', 'copy number gain', '11', 230616, 134938470, 134707855, '', 'See cases', 'no assertion criteria provided', 'Pathogenic', 217, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (793871, 'NM_000518.5(HBB):c.316-246C>T', 'single nucleotide variant', '11', 5225972, 5225972, 1, 'intron variant', 'not provided', 'criteria provided, single submitter', 'Benign', 195, 'Benign', 'Benign', 'Benign', true, true, true, true),
  (869241, 'NM_000518.5(HBB):c.89del (p.Gly30fs)', 'Deletion', '11', 5226933, 5226933, 1, 'frameshift variant', 'Beta thalassemia', 'no assertion criteria provided', 'Pathogenic', 189, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (36320, 'NM_000518.5(HBB):c.316-70C>G', 'single nucleotide variant', '11', 5225796, 5225796, 1, 'intron variant', 'not specified;not provided', 'criteria provided, multiple submitters, no conflicts', 'Benign', 231, 'Benign', 'Benign', 'Benign', true, true, true, true),
  (694445, 'NM_000518.5(HBB):c.190C>A (p.His64Asn)', 'single nucleotide variant', '11', 5226702, 5226702, 1, 'missense variant', 'Beta thalassemia;METHEMOGLOBINEMIA, BETA TYPE', 'criteria provided, multiple submitters, no conflicts', 'Pathogenic', 202, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (2862763, 'NM_000518.5(HBB):c.315+411A>G', 'single nucleotide variant', '11', 5226166, 5226166, 1, 'intron variant', 'not provided', 'criteria provided, single submitter', 'Benign', 16, 'Benign', 'Benign', 'Benign', true, true, true, true),
  (563883, 'GRCh37/hg19 11p15.5-15.1(chr11:230615-17099213)x3', 'copy number gain', '11', 230615, 17099213, 16868599, '', 'not provided', 'no assertion criteria provided', 'Pathogenic', 208, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (869264, 'NM_000518.5(HBB):c.111_118del (p.Trp38fs)', 'Deletion', '11', 5226774, 5226781, 8, 'frameshift variant', 'Beta thalassemia', 'no assertion criteria provided', 'Pathogenic', 181, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (2131064, 'NM_000518.5(HBB):c.316-216G>C', 'single nucleotide variant', '11', 5225942, 5225942, 1, 'intron variant', 'not provided', 'criteria provided, single submitter', 'Benign', 58, 'Benign', 'Benign', 'Benign', true, true, true, true),
  (15613, 'NM_000518.5(HBB):c.205C>T (p.Leu69Phe)', 'single nucleotide variant', '11', 5226687, 5226687, 1, 'missense variant', 'Beta-thalassemia HBB/LCRB;Erythrocytosis, familial, 6;Hereditary persistence of fetal hemoglobin;METHEMOGLOBINEMIA, BETA TYPE;Heinz body anemia;Sickle cell-hemoglobin SS disease;Malaria, susceptibility to;Alpha thalassemia spectrum;Dominant beta-thalassemia;not provided', 'criteria provided, multiple submitters, no conflicts', 'Pathogenic', 237, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (869343, 'NM_000518.5(HBB):c.153del (p.Pro52fs)', 'Deletion', '11', 5226739, 5226739, 1, 'frameshift variant', 'Beta thalassemia', 'no assertion criteria provided', 'Pathogenic', 161, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (1112903, 'NM_000518.5(HBB):c.315+391C>A', 'single nucleotide variant', '11', 5226186, 5226186, 1, 'intron variant', 'not provided', 'criteria provided, single submitter', 'Benign', 138, 'Benign', 'Benign', 'Benign', true, true, true, true),
  (869283, 'NM_000518.5(HBB):c.354del (p.Phe119fs)', 'Deletion', '11', 5225688, 5225688, 1, 'frameshift variant', 'Beta thalassemia', 'no assertion criteria provided', 'Pathogenic', 175, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (869246, 'NM_000518.5(HBB):c.92+1G>C', 'single nucleotide variant', '11', 5226929, 5226929, 1, 'splice donor variant', 'Beta thalassemia', 'no assertion criteria provided', 'Pathogenic', 187, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (15519, 'NM_000518.5(HBB):c.3G>A (p.Met1Ile)', 'single nucleotide variant', '11', 5227019, 5227019, 1, 'missense variant;initiator_codon_variant', 'not specified;not provided;Dominant beta-thalassemia;Beta thalassemia', 'criteria provided, multiple submitters, no conflicts', 'Pathogenic', 241, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (15365, 'NM_000518.5(HBB):c.431A>C (p.His144Pro)', 'single nucleotide variant', '11', 5225611, 5225611, 1, 'missense variant', 'not provided', 'criteria provided, single submitter', 'Pathogenic', 259, 'Pathogenic', 'Pathogenic', 'Pathogenic', true, true, true, true),
  (256345, 'NM_000518.5(HBB):c.315+16G>C', 'single nucleotide variant', '11', 5226561, 5226561, 1, 'intron variant', 'not specified;not provided;Beta thalassemia', 'criteria provided, multiple submitters, no conflicts', 'Benign', 224, 'Benign', 'Benign', 'Benign', true, true, true, true)
on conflict (clinvar_id) do update set
  variation_name = excluded.variation_name,
  variant_type = excluded.variant_type,
  chromosome = excluded.chromosome,
  start_grch38 = excluded.start_grch38,
  stop_grch38 = excluded.stop_grch38,
  variant_length = excluded.variant_length,
  molecular_consequence = excluded.molecular_consequence,
  traits = excluded.traits,
  review_status = excluded.review_status,
  ground_truth_label = excluded.ground_truth_label,
  test_index = excluded.test_index,
  classical_prediction = excluded.classical_prediction,
  quantum_sim_prediction = excluded.quantum_sim_prediction,
  quantum_hw_prediction = excluded.quantum_hw_prediction,
  classical_correct = excluded.classical_correct,
  quantum_sim_correct = excluded.quantum_sim_correct,
  quantum_hw_correct = excluded.quantum_hw_correct,
  is_featured = excluded.is_featured;
