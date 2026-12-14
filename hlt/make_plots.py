#!/usr/bin/env python3
"""Generate CMSSW / HLT tracking validation comparison TCanvases into a single ROOT file.

Uses CMSSW's Validation.RecoTrack.plotting framework to draw only the kept
validation categories as ROOT TCanvas files, merges them into a single ROOT
file organized by category TDirectory (matching LSTPerformanceWeb's JSROOT
viewer), and optionally exports selected canvases to PNG for PR comments.
"""

import argparse
import os
import tempfile

import ROOT

ROOT.gROOT.SetBatch(True)

from Validation.RecoTrack.plotting.validation import SimpleSample, SimpleValidation
import Validation.RecoTrack.plotting.trackingPlots as trackingPlots


def _ignore(_algo, _quality):
    return False


def _limit_cmssw_general(algo, quality):
    return algo == "ootb" and quality in ("", "highPurity")


def _limit_cmssw_building(algo, quality):
    return algo == "highPtTripletStep" and quality == ""


def _limit_hlt(algo, quality):
    return algo == "hltGeneral" and quality == ""


def _read_canvas(root_path, stem):
    in_file = ROOT.TFile.Open(root_path, "READ")
    if not in_file or in_file.IsZombie():
        raise RuntimeError(f"Failed to open ROOT file: {root_path}")
    canvas = in_file.Get(stem)
    if not isinstance(canvas, ROOT.TCanvas):
        canvas = None
        for key in in_file.GetListOfKeys():
            if key.GetClassName() == "TCanvas":
                canvas = key.ReadObj()
                break
    if canvas is None:
        in_file.Close()
        raise RuntimeError(f"No TCanvas found in {root_path}")
    return in_file, canvas


def main():
    parser = argparse.ArgumentParser(
        description="Generate tracking validation TCanvases into a single ROOT file."
    )
    parser.add_argument(
        "files",
        metavar="file",
        type=str,
        nargs="+",
        help="Input harvested DQM ROOT files (reference first, PR second)",
    )
    parser.add_argument(
        "--mode",
        choices=("cmssw", "hlt"),
        required=True,
        help="Workflow mode determining which plotters and categories to produce",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=str,
        default="plots.root",
        help="Output ROOT file path (default: plots.root)",
    )
    parser.add_argument(
        "--png",
        action="append",
        default=[],
        metavar="CATEGORY:STEM:OUT_PNG",
        help="Export a specific canvas to PNG (may be repeated)",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=0,
        help="Number of parallel worker processes (default: 0 = all CPUs)",
    )
    opts = parser.parse_args()

    for path in opts.files:
        if not os.path.exists(path):
            parser.error(f"DQM file {path} does not exist")

    if opts.mode == "cmssw":
        categories = [
            "plots_ootb",
            "plots_highPurity",
            "plots_building_highPtTripletStep",
        ]
        plotters = [trackingPlots.plotter, trackingPlots.plotterExt]
        limit_kwargs = {
            "limitSubFoldersOnlyTo": {
                "": _limit_cmssw_general,
                "allTPEffic": _ignore,
                "fromPV": _ignore,
                "fromPVAllTP": _ignore,
                "tpPtLess09": _ignore,
                "tpEtaGreater2p7": _ignore,
                "seeding": _ignore,
                "building": _limit_cmssw_building,
                "bhadron": _ignore,
                "displaced": _ignore,
            }
        }
    else:
        categories = ["plots_hlt_hltGeneral"]
        plotters = [trackingPlots.plotterHLT, trackingPlots.plotterHLTExt]
        limit_kwargs = {
            "limitSubFoldersOnlyTo": {
                "hlt": _limit_hlt,
            }
        }

    sample = SimpleSample(
        "plots",
        "Sample",
        [(f, os.path.basename(f).replace(".root", "")) for f in opts.files],
    )

    with tempfile.TemporaryDirectory(prefix="plots_root_") as tmp_dir:
        val = SimpleValidation([sample], tmp_dir, nProc=opts.jobs)
        val.doPlots(
            plotters,
            plotterDrawArgs={"saveFormat": ".root"},
            **limit_kwargs,
        )

        out_file = ROOT.TFile.Open(opts.output, "RECREATE")
        if not out_file or out_file.IsZombie():
            raise RuntimeError(f"Failed to create output ROOT file: {opts.output}")

        total_canvases = 0
        try:
            for cat in categories:
                cat_dir = os.path.join(tmp_dir, cat)
                if not os.path.isdir(cat_dir):
                    raise RuntimeError(
                        f"Expected plot category directory not found: {cat_dir}"
                    )
                root_files = sorted(
                    f
                    for f in os.listdir(cat_dir)
                    if f.endswith(".root") and os.path.isfile(os.path.join(cat_dir, f))
                )
                if not root_files:
                    raise RuntimeError(f"No .root plot files found in {cat_dir}")

                tdir = out_file.mkdir(cat)
                for fname in root_files:
                    stem = fname[:-5]
                    fpath = os.path.join(cat_dir, fname)
                    in_file, canvas = _read_canvas(fpath, stem)
                    try:
                        tdir.cd()
                        canvas.Write(stem, ROOT.TObject.kOverwrite)
                        total_canvases += 1
                    finally:
                        in_file.Close()
        finally:
            out_file.Close()

        print(
            f"Wrote {total_canvases} TCanvases across {len(categories)} categories to {opts.output}"
        )

        for spec in opts.png:
            parts = spec.split(":", 2)
            if len(parts) != 3:
                raise ValueError(
                    f"Invalid --png specification '{spec}'; expected CATEGORY:STEM:OUT_PNG"
                )
            cat, stem, png_path = parts
            fpath = os.path.join(tmp_dir, cat, f"{stem}.root")
            if not os.path.isfile(fpath):
                raise RuntimeError(
                    f"Cannot export PNG; plot ROOT file not found: {fpath}"
                )
            in_file, canvas = _read_canvas(fpath, stem)
            try:
                canvas.Draw()
                canvas.SaveAs(png_path)
            finally:
                in_file.Close()
            if not os.path.isfile(png_path) or os.path.getsize(png_path) == 0:
                raise RuntimeError(f"Failed to export PNG: {png_path}")
            print(f"Exported PNG: {png_path}")


if __name__ == "__main__":
    main()
