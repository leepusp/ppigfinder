#!/usr/bin/env python3
"""Hover balloons (tooltips) that explain every top-bar menu, submenu item
and panel button of the main window.

The legacy window builds its menus in several places and some menus
(Recent Files, System, Project) are only added after start-up, so the
explanations live here, keyed by the *normalised* label of each action
(emoji, shortcuts in parentheses, ``&`` and punctuation are ignored).
``apply_menu_balloons(window)`` is idempotent and can be called again
whenever menus are rebuilt.
"""

from __future__ import annotations

import html
import re

try:
    from PyQt6.QtWidgets import QMenu
except Exception:  # pragma: no cover - PyQt5 fallback
    from PyQt5.QtWidgets import QMenu


def normalize_label(text: str) -> str:
    """Lower-case ASCII words of a menu label, without emoji/shortcuts."""
    value = (text or "").replace("&&", "&")
    # Drop only shortcut / size hints; keep words such as "(TSV)" or "(SSH/SFTP)".
    value = re.sub(r"\([^)]*(?:Ctrl|Shift|F\d+|%|P\+S)[^)]*\)", " ", value)
    value = re.sub(r"[^0-9A-Za-z]+", " ", value)
    return " ".join(value.lower().split())


# normalised label -> (title shown in bold, explanation)
BALLOONS: dict[str, tuple[str, str]] = {
    # ── Top-level menus ────────────────────────────────────────────
    "file": ("File", "Open genomes, HMM libraries and AlphaFold 3 results; save and reopen projects; export ORFs and figures; quit."),
    "parameters": ("Parameters", "Settings that control ORF prediction, BLAST, HMM search and how the genome map and PPI plots are drawn."),
    "export": ("Export", "One place for every export: genome map, ORF tables and sequences, PPI map and analysis plots, AF3 tables, whole-window PDF."),
    "help": ("Help", "Manual, tutorial, installation notes, environment check, guides for the result views, references and About."),
    "window": ("Window", "Window size presets, custom size, fullscreen and re-centering."),
    "recent files": ("Recent Files", "Genome files opened before. Click one to open it again without browsing."),
    "system": ("System", "Technical tools: which backends are installed, SSH connections to a server, and import/export of AlphaFold 3 inputs and results."),
    "project": ("Project", "Portable snapshot of the whole analysis (genome, ORFs, annotations, AF3 table) to share or archive."),

    # ── File ───────────────────────────────────────────────────────
    "open fasta": ("Open FASTA (Ctrl+O)", "Open a nucleotide genome (FASTA). ORFs are predicted automatically with the method chosen under Translate genome."),
    "load hmm": ("Load HMM", "Load one or more .hmm profile files (for example from Pfam). They are used to label ORFs with protein domains. Needs HMMER3, native or through WSL."),
    "load af3 results directory": ("Load AF3 results directory", "Read a folder of AlphaFold 3 predictions and fill the AF3 table results (ipTM, PAE_min, contacts, motifs). Switches to that tab afterwards."),
    "save project": ("Save Project (Ctrl+S)", "Save genome, ORFs, HMM hits, AF3 jobs and result metadata into the current project file."),
    "save project as full copy": ("Save Project As (Ctrl+Shift+S)", "Save an independent full copy of the project under a new name. The original file is not changed."),
    "open project": ("Open Project (Ctrl+Shift+O)", "Restore a project saved earlier, with all ORFs, annotations and AF3 results."),
    "save orfs fasta": ("Save ORFs (FASTA)", "Write the protein sequences of all predicted ORFs into one multi-FASTA file."),
    "report tsv": ("Report (TSV)", "Export the ORF table (coordinates, HMM, BLAST and AF3 columns) as a tab-separated file for Excel or R."),
    "export figure": ("Export Figure (Ctrl+Shift+P)", "Save the current window as a vector PDF (editable in Illustrator or Inkscape). The shortcut P+S saves it silently to the ppigFinder_figures folder."),
    "quit": ("Quit (Ctrl+Q)", "Close ppigfinder. It asks first if a server operation is still running."),

    # ── Parameters ─────────────────────────────────────────────────
    "orf analysis parameters": ("ORF Analysis Parameters", "Gene-prediction settings: start codons, minimum ORF length and mode (Pyrodigal, six-frame or hybrid). Applies the next time you translate the genome."),
    "blast parameters": ("BLAST Parameters", "BLASTp settings: E-value cutoff, word size, maximum targets and threads."),
    "hmm parameters": ("HMM Parameters", "HMMER3 settings: E-value, score thresholds (including Pfam gathering cutoffs) and domain inclusion rules."),
    "genome map": ("Genome Map options", "Choose what the genome map shows: scale numbers, ORF labels and other display options."),
    "ppi analysis plots": ("PPI Analysis Plots", "Display options for the PPI Analysis plots (colours, labels, thresholds)."),

    # ── Export ─────────────────────────────────────────────────────
    "genome map pdf vector": ("Genome Map to PDF", "Save the genome map as a vector PDF, sharp at any zoom, ready for a paper figure."),
    "orf table tsv": ("ORF table (TSV)", "Table of all ORFs (position, strand, size, GC%, annotations) as tab-separated text."),
    "orf table with sequences tsv": ("ORF table with sequences (TSV)", "Same table, plus the DNA and protein sequence of every ORF in extra columns. Large for big genomes."),
    "orf proteins fasta": ("ORF proteins (FASTA)", "Protein sequences of all ORFs in FASTA format, e.g. for BLAST or ColabFold."),
    "orf dna fasta": ("ORF DNA (FASTA)", "Nucleotide sequences of all ORFs in FASTA format."),
    "full report tsv": ("Full report (TSV)", "Everything known about each ORF in one table: HMM, BLAST and AF3 columns."),
    "genomic ppi map svg": ("Genomic PPI Map to SVG", "Save the arc map of predicted interactions as an editable vector image."),
    "ppi arcs tsv": ("PPI arcs (TSV)", "List of the arcs drawn in the PPI Map (partner pairs and their scores) as a table."),
    "ppi analysis current view svg": ("PPI Analysis view to SVG", "Save the plot currently open in PPI Analysis as an editable vector image."),
    "ppi analysis current view png": ("PPI Analysis view to PNG", "Save the plot currently open in PPI Analysis as a raster image."),
    "af3 results table tsv": ("AF3 results table (TSV)", "Export the per-pair AlphaFold 3 table (ipTM, PAE_min, contact fraction, confidence class) as tab-separated text."),
    "af3 motifs tsv": ("AF3 motifs (TSV)", "Export the interface motifs detected from the contact maps."),
    "af3 interface anchor windows fasta": ("AF3 anchor windows (FASTA)", "Export the sequence windows around the best PAE_min contact of each pair (size set by the anchor-window spin)."),
    "whole window pdf screenshot": ("Whole window to PDF (Ctrl+Shift+P)", "Capture the entire ppigfinder window as a vector PDF. Handy for figures and bug reports."),

    # ── Help ───────────────────────────────────────────────────────
    "manual": ("Manual", "Full user manual: windows, workflow stages, exports, projects, backends."),
    "tutorial": ("Tutorial", "Step-by-step walk-through of a typical analysis from FASTA to PPI map."),
    "installation guide": ("Installation Guide", "How to install ppigfinder and its dependencies on Windows, Linux and macOS."),
    "system check": ("System Check", "Checks BLAST+, HMMER3 (native or WSL), Pyrodigal and other pieces, in plain language. Export the report when asking for support."),
    "interaction results analysis guide": ("Interaction Results guide", "How to read the AF3 table results: ipTM, PAE_min, contacts, confidence classes."),
    "genomic ppi map guide": ("Genomic PPI Map guide", "How to read and configure the arcs, thresholds and labels of the PPI Map."),
    "ppi analysis guide": ("PPI Analysis guide", "What the six analysis views show and how to interpret them."),
    "references methodology": ("References and methodology", "Methods, tools and papers behind the analyses."),
    "about": ("About", "Version, authors and licence information."),

    # ── Window ─────────────────────────────────────────────────────
    "small": ("Small (60%)", "Resize the window to 60% of the screen."),
    "medium": ("Medium (75%)", "Resize the window to 75% of the screen."),
    "large": ("Large (85%)", "Resize the window to 85% of the screen."),
    "x large": ("X-Large (95%)", "Resize the window to 95% of the screen."),
    "maximize": ("Maximize", "Fill the whole screen, keeping the title bar."),
    "custom size": ("Custom size (Ctrl+Shift+W)", "Type any size, as a percentage of the screen or in pixels."),
    "toggle fullscreen": ("Toggle Fullscreen (F11)", "Switch between fullscreen and normal window."),
    "re center on screen": ("Re-center on screen", "Move the window back to the middle of the screen."),
    "reset to default size": ("Reset to default size", "Return to the default window size (85% by 90% of the screen)."),

    # ── System ─────────────────────────────────────────────────────
    "capabilities and integrations": ("Capabilities and Integrations", "Shows which tools were found on this computer (BLAST+, HMMER3, Pyrodigal, AlphaFold 3 connections) and what each one enables. Use Refresh to detect again."),
    "remote connections ssh sftp": ("Remote Connections (SSH/SFTP)", "Save and test SSH/SFTP connection profiles (host, user, port) for a server or cluster used to run AlphaFold 3 jobs. Passwords and keys are never stored."),
    "export af3 server json": ("Export AF3 Server JSON", "Create JSON files from the selected ORFs for the AlphaFold Server website."),
    "prepare native af3 json from selected orfs": ("Prepare Native AF3 JSON", "Create native AlphaFold 3 input files from the selected ORFs, to run on your own machine or through Slurm (see Submit AF3)."),
    "import af3 results folder": ("Import AF3 Results Folder", "Load a folder of finished AlphaFold 3 predictions into the AF3 table results (same as File, Load AF3 results directory)."),
    "export af3 results table": ("Export AF3 Results Table", "Save the AF3 results table to a file."),

    # ── Project ────────────────────────────────────────────────────
    "export project snapshot v3": ("Export Project Snapshot v3", "Save the whole analysis state as a versioned .ppigfinder.json snapshot that can be shared or archived."),
    "import project snapshot v3": ("Import Project Snapshot v3", "Load a snapshot made by Export Project Snapshot v3 into this window."),

    # ── Recent Files ───────────────────────────────────────────────
    "no recent files": ("No recent files", "Genome files you open will be listed here."),
    "clear recent files": ("Clear recent files", "Empty this list. Your files are not deleted."),

    # ── Right-panel buttons on the top bar ─────────────────────────
    "genome": ("Genome", "Linear map of every predicted ORF with strand, HMM/Pfam hits and backend status. Starting point after loading a FASTA."),
    "blast q": ("BLAST Q (query)", "Paste or load a protein and run BLASTp against UniProt, RefSeq or your own database."),
    "blast r": ("BLAST R (results)", "Hits of the latest BLASTp run with E-value, identity and alignment."),
    "dna": ("DNA", "Nucleotide sequence of the selected region, with codon highlighting and copy/export."),
    "protein": ("Protein", "Translated sequence of the selected ORF, with copy/export."),
    "domains": ("Domains", "Every HMM/Pfam domain hit found per ORF across the genome."),
    "neighborhood": ("Neighborhood", "ORFs next to the selected one with their domains and strands. Useful for genomic-context and operon analysis."),
    "hmm": ("HMM", "Manage HMM profiles: load, search and view hits against all ORFs."),
    "alphafold": ("AlphaFold", "Build AlphaFold 3 jobs from selected ORFs (pairs, all-vs-all, genomic or neighbour interactome, HMM hits). Exports JSON for the server, ColabFold or Slurm."),
    "submit af3": ("Submit AF3", "Send AlphaFold 3 jobs to a Slurm cluster over SSH. Tabs: Connect, Submit jobs (resources, upload, submit; big lists are split automatically), Monitor (job status, previous submissions, download) and Results."),
    "af3 table results": ("AF3 table results", "Ranked table of predicted pairs: ipTM, PAE_min, contact maps, interface windows and motifs."),
    "ppi map": ("PPI Map", "Genome-wide arcs joining predicted partners, coloured by confidence. Good for spotting operon-like clusters."),
    "ppi analysis": ("PPI Analysis", "Six views of the interactome: per-ORF scatter, histogram, ROC, PAE_min versus ipTM, genomic density and Pfam by Pfam heatmap."),
}


def balloon_html(title: str, text: str, width: int = 340) -> str:
    """Rich-text tooltip that wraps at a readable width."""
    return (
        f"<qt><table width='{width}'><tr><td>"
        f"<b>{html.escape(title)}</b><br>{html.escape(text)}"
        f"</td></tr></table></qt>"
    )


def lookup(label: str):
    return BALLOONS.get(normalize_label(label))


def _set_action_tip(action) -> bool:
    entry = lookup(action.text())
    if entry is None:
        return False
    tip = balloon_html(*entry)
    if action.toolTip() != tip:
        action.setToolTip(tip)
    try:
        action.setStatusTip(entry[1])
    except Exception:
        pass
    return True


def _apply_menu(menu) -> None:
    try:
        menu.setToolTipsVisible(True)
    except Exception:
        pass
    for action in menu.actions():
        if action.isSeparator():
            continue
        _set_action_tip(action)
        sub = action.menu()
        if sub is not None:
            _apply_menu(sub)
    if not getattr(menu, "_ppig_balloons_hooked", False):
        try:
            # Dynamic menus (Recent Files) are rebuilt right before showing.
            menu.aboutToShow.connect(lambda m=menu: _apply_menu(m))
            menu._ppig_balloons_hooked = True
        except Exception:
            pass


def apply_menu_balloons(window) -> None:
    """Attach explanatory balloons to every menu title, item and panel
    button of the main window's menu bar."""
    try:
        bar = window.menuBar()
    except Exception:
        return
    for action in bar.actions():
        _set_action_tip(action)
        sub = action.menu()
        if sub is not None:
            _apply_menu(sub)


def unexplained_actions(window) -> list[str]:
    """Labels of menu-bar actions (recursively) with no explanation."""
    missing: list[str] = []

    def walk(actions):
        for action in actions:
            if action.isSeparator():
                continue
            if lookup(action.text()) is None and not action.text().endswith(
                (".fna", ".fasta", ".fa", ".gb", ".gbk", ".dna", ".fna.gz")
            ):
                missing.append(action.text())
            if action.menu() is not None:
                walk(action.menu().actions())

    walk(window.menuBar().actions())
    return missing
