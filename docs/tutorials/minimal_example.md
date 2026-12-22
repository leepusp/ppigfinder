# Minimal example: build AlphaFold 3 jobs from one ORF

This example takes one ORF of the *Xanthomonas citri* pv. citri 306 genome and builds two kinds of AlphaFold 3 job lists with the graphical interface: a **homodimer** and a **screen against its 5 upstream and 5 downstream neighbors**. It needs no GPU and no cluster. Running the predictions is a separate step (see the [execution guide](../user_manual/hpc_submission.md)).

Software version used for the reference run: ppigfinder 2.10.0, archived at [10.5281/zenodo.24683167](https://doi.org/10.5281/zenodo.24683167).

## Input

| Item | Value |
|---|---|
| Genome | NCBI nucleotide accession [AE008923.1](https://www.ncbi.nlm.nih.gov/nuccore/AE008923.1), FASTA |
| ORF prediction | Pyrodigal, from the genome translation menu, default parameters |
| Expected ORF count | 4,303 ORFs (shown as "4303 of 4303" under the genome map) |
| Example ORF | ORF2601, 557 aa, 3,088,229 to 3,089,903, HMM hit PF02534 VirD4 [122-550] |

The genome is not bundled: download it from NCBI and keep the accession and download date. ORF numbers depend on the genome and the Pyrodigal version and settings. If your ORF IDs differ, choose the ORF with the same coordinates and length, and report the difference.

## Steps

1. **Load a genome file** and choose the FASTA. Run **Translate genome** with Pyrodigal and confirm the ORF count.
2. Optionally run **Annotate all ORFs HMM** to see the Pfam labels in the HMM column.
3. In the ORF table, select **ORF2601**.
4. Right-click and open **AlphaFold 3...**. The submenu offers three actions:

![Context menu of an ORF with the AlphaFold 3 actions](../assets/screenshots/minimal-context-menu.webp)

### Example A: homodimer

Choose **Add + Predict homodimer**. The AlphaFold tab opens and the job list receives one job.

![Homodimer job added for ORF2601](../assets/screenshots/minimal-homodimer.webp)

Expected output (job list, before any prediction):

| Job | Hit | Partner | Residues | Status |
|---|---|---|---:|---|
| ORF2601_homodimer_tbl | ORF2601 | ORF2601 | 1114 | pending |

1,114 residues are two copies of the 557-aa protein.

### Example B: ORF against its 5 neighbors

Choose **Add + Predict vs 5 neighbors** (Neighbors = 5, mode "Pairs (Hit vs Neighbor)"). The status bar reports "10 neighbor jobs from 1 ORF(s), N=5".

![Ten neighbor jobs for ORF2601](../assets/screenshots/minimal-neighbors.webp)

Expected output (job list, before any prediction):

| Job | Partner | Residues (pair) |
|---|---|---:|
| ORF2601_vs_ORF2596_up5_tbl | ORF2596 | 903 |
| ORF2601_vs_ORF2597_up4_tbl | ORF2597 | 946 |
| ORF2601_vs_ORF2598_up3_tbl | ORF2598 | 812 |
| ORF2601_vs_ORF2599_up2_tbl | ORF2599 | 900 |
| ORF2601_vs_ORF2600_up1_tbl | ORF2600 | 693 |
| ORF2601_vs_ORF2602_dn1_tbl | ORF2602 | 637 |
| ORF2601_vs_ORF2603_dn2_tbl | ORF2603 | 1230 |
| ORF2601_vs_ORF2604_dn3_tbl | ORF2604 | 970 |
| ORF2601_vs_ORF2605_dn4_tbl | ORF2605 | 626 |
| ORF2601_vs_ORF2606_dn5_tbl | ORF2606 | 647 |

`up` and `dn` mean upstream and downstream, counted from the example ORF. "Residues" is the total of both chains (557 plus the partner).

## Next step and what this example does not include

Use **Export AF3 JSON** (or **Export ColabFold FASTA**) to write the inputs, or send them to a cluster from the **Submit AF3** panel. Each finished prediction produces an AlphaFold 3 output folder (model, `summary_confidences` and `confidences` JSON), which **Import local AF3 results** loads into the **AF3 table results** tab with ipTM, PAE and the other confidence columns.

This example shows only the job lists. It does **not** include predicted structures or confidence values, and it makes no claim about the interactions of ORF2601. Prediction results depend on the AlphaFold 3 version, the model parameters, seeds and databases used.
