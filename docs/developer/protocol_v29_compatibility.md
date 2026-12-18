# Protocol-era interface compatibility (candidate)

Reference: Bio-protocol manuscript 2607744, Figures 1–6 and protocol sections F–L.
The historical Git import identifies itself as v2.9.14; its equivalence to the
coauthor's archived Drive copy and to the numerical results still needs to be
confirmed. This is not a release and makes no pixel-identical claim.

## Visual behaviour

The direct scientific navigation, AlphaFold selection and generation controls,
custom complex builder and four Submit AF3 tabs retain the classic workflow.
At narrower pane widths, toolbar controls wrap onto additional rows instead
of compressing labels. Related labels and inputs stay together. The AF3
results column widths accommodate their headings while retaining horizontal
scroll, interactive resizing, column sorting and the original data model.

## Section G / Figure 3: correspondence

| Manuscript step | Current candidate | Pending differences |
|---|---|---|
| G1: connect through SSH | Connect to Server, SSH key/agent or password, optional SSH alias; port 0 uses SSH configuration or port 22 | Real connection still needs validation on target institution |
| G2: directory, command, scheduler, activation | HPC workspace, automatic experiment path, Official Python/Apptainer/Docker/Custom command, activation script; Slurm resources | The managed scheduler is Slurm only; standalone is separate. No PBS/Torque or LSF execution claim. Command preview is not a live activation test. |
| G3: session jobs, grouped JSON, files | Load jobs from current session or JSON files (individual objects or arrays); normalized native protein inputs | No separate legacy Grouped JSON generator in this panel. Use Predictions per task for scheduler grouping, which is not grouped JSON serialization. |
| G4: seeds and templates | Model seeds and template policy retained | Review actual configured defaults; do not infer the exact historical recycle/sample settings from the interface |
| G5: job name and directory | Experiment name and resolved HPC experiment path | Naming/staging differs from the historical timestamp-prefix and remote-subdir controls |
| G6: command template/profile | Backend and Custom command template, saved within project execution state | No dedicated named terminal-profile manager in this panel |
| G7: preview and transfer | Preview AF3 command in Connect and Submit jobs; Upload + Submit all (or Stage + Submit all); Upload only (SFTP) / Stage only (no submission), and advanced Export bundle / Upload or Stage bundle | Preview is first-job command, not editable resolved shell text; edit the Custom command field instead. Transfer-only prepares and verifies a bundle; use advanced Submit to Slurm later if desired. |
| G8: monitor | Job ID, Refresh array status, Cancel array, Recover experiment; operation log | No dedicated legacy auto-refresh, queue-filter or export-history UI in this panel |
| G9: results | Download results and logs, then Import local AF3 results | Download is not auto-import; no legacy per-folder remote-file selection |
| H: alternative Slurm arrays | Native AF3 bundle, predictions per task and Slurm resources | Verify historical anti-OOM export and actual cluster operation separately |

The newer backend preserves its existing normalization, verified staging,
authentication, resource validation, scheduler and result-import logic.
These distinctions should remain explicit when revising the manuscript
unless the corresponding missing features are implemented and tested.

## Scientific validation to reproduce

Use the original VirD4 reference genome, ORF numbering, HMM annotations and
archived model outputs. Compare the reported 4,302 generated pairs and
4,303 imported models, ranking, plots, exported tables and the settings used
for each figure. In Figure 5 set the worked-example MED cutoff to 5 Å if
needed (the application default is 8 Å). Test SSH, AF3 execution in an authorized
Slurm allocation, monitored completion, download and explicit result import.
No claim of having repeated the experimental dataset is made by GUI tests.
