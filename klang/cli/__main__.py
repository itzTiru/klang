"""Klang CLI entry point."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import click

from klang import __version__
from klang.core.detect import detect_dacs
from klang.core.models import Dac
from klang.core.pipewire import (
    NoPlaybackFormatError,
    collect_graph_rates,
    config_path,
    graph_config_path,
    render_config,
    render_graph_config,
)
from klang.core.verify import (
    check_bit_perfect,
    find_sink_node_name,
    generate_sine_wav,
    hw_params_path,
    parse_hw_params,
    profile_hint,
)


@click.group(help="Bit-perfect audio for Linux, in three clicks.")
@click.version_option(__version__, prog_name="klang")
def cli() -> None:
    pass


@cli.command()
@click.option("--include-all", is_flag=True, help="Include non-USB playback devices.")
def detect(include_all: bool) -> None:
    """List playback-capable sound cards and their capabilities."""
    dacs = detect_dacs(include_all=include_all)
    if not dacs:
        click.echo("No DACs detected.")
        return
    for d in dacs:
        tag = "USB" if d.is_usb else "non-USB"
        header = f"card{d.card_index} [{d.card_id}] {d.name}  ({tag})"
        if d.is_usb and d.vendor_id and d.product_id:
            header += f"  {d.vendor_id}:{d.product_id}"
        click.echo(header)
        if not d.playback_formats:
            click.echo("    (no playback formats reported)")
            continue
        click.echo(
            f"    max: {d.max_bits}-bit / {d.max_rate} Hz" + ("  DSD" if d.supports_dsd else "")
        )
        rates = ", ".join(str(r) for r in d.supported_rates)
        click.echo(f"    rates: {rates}")


@cli.command()
@click.argument("dac_id")
@click.option("--write", is_flag=True, help="Write the config file (otherwise dry-run to stdout).")
@click.option("--system", is_flag=True, help="Write to /etc instead of the user config dir.")
@click.option("--force", is_flag=True, help="Overwrite an existing config file.")
@click.option("--dsd", is_flag=True, help="Target the DAC's DSD (DoP) altset instead of PCM.")
def configure(dac_id: str, write: bool, system: bool, force: bool, dsd: bool) -> None:
    """Generate a bit-perfect WirePlumber config for DAC_ID.

    DAC_ID may be a card index (e.g., 1) or a card id (e.g., Audio).
    """
    dac = _resolve_dac(dac_id)
    try:
        config = render_config(dac, dsd=dsd)
    except NoPlaybackFormatError as exc:
        raise click.ClickException(str(exc)) from exc

    all_dacs = detect_dacs(include_all=True)
    graph_rates = collect_graph_rates(all_dacs)
    graph_config = render_graph_config(graph_rates)

    wp_path = config_path(dac, system=system, dsd=dsd)
    pw_path = graph_config_path(system=system)

    if not write:
        click.echo(f"# would write WirePlumber drop-in: {wp_path}")
        click.echo(config, nl=False)
        click.echo(f"\n# would write PipeWire graph drop-in: {pw_path}")
        click.echo(graph_config, nl=False)
        click.echo("# re-run with --write to apply, then:")
        click.echo("#   systemctl --user restart pipewire pipewire-pulse wireplumber")
        return

    if wp_path.exists() and not force:
        raise click.ClickException(f"{wp_path} already exists (pass --force to overwrite)")
    wp_path.parent.mkdir(parents=True, exist_ok=True)
    wp_path.write_text(config)
    click.echo(f"wrote {wp_path}")

    pw_path.parent.mkdir(parents=True, exist_ok=True)
    pw_path.write_text(graph_config)
    click.echo(f"wrote {pw_path}")

    click.echo("restart audio stack to apply:")
    click.echo("  systemctl --user restart pipewire pipewire-pulse wireplumber")
    click.echo(
        "after restart, confirm the card is on its Analog Stereo profile, some "
        "cards switch to Digital/SPDIF or Pro Audio on restart, which breaks "
        "headphone stereo:"
    )
    click.echo(f"  pactl list cards | grep -B1 'Active Profile' | grep -A1 '{dac.name}'")
    click.echo("  pactl set-card-profile alsa_card.usb-... output:analog-stereo  # if needed")


@cli.command()
@click.argument("dac_id")
@click.option("--rate", type=int, default=None, help="Source rate in Hz. Defaults to DAC max.")
@click.option("--duration", type=float, default=3.0, help="Tone length in seconds.")
@click.option("--freq", type=float, default=1000.0, help="Tone frequency in Hz.")
def verify(dac_id: str, rate: int | None, duration: float, freq: float) -> None:
    """Play a sine tone and confirm ALSA ran at the source rate (bit-perfect)."""
    dac = _resolve_dac(dac_id)
    if not dac.playback_formats:
        raise click.ClickException(
            f"card{dac.card_index} reports no playback formats; cannot pick a rate."
        )
    target_rate = rate if rate is not None else dac.max_rate
    if target_rate not in dac.supported_rates:
        supported = ", ".join(str(r) for r in dac.supported_rates)
        raise click.ClickException(
            f"{target_rate} Hz not supported by card{dac.card_index}. Supported: {supported}"
        )
    if shutil.which("pw-cat") is None:
        raise click.ClickException("pw-cat not found on PATH; install the pipewire package.")

    wav_bytes = generate_sine_wav(rate=target_rate, duration=duration, freq=freq)
    hw_file = hw_params_path(dac.card_index)
    target_node = find_sink_node_name(dac.name)

    routing = f"→ {target_node}" if target_node else "→ default sink"
    click.echo(
        f"Playing a {freq:g} Hz sine at {target_rate} Hz for {duration:g}s through "
        f"card{dac.card_index} [{dac.card_id}] {routing}..."
    )
    if target_node is None:
        click.echo(
            "  warning: no PipeWire sink matched the DAC's card name; audio will go "
            "to the default sink instead. Verification may fail if the default isn't "
            "this DAC."
        )
    hint = profile_hint(target_node)
    if hint is not None:
        click.echo(f"  warning: {hint}")

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp.write(wav_bytes)
        tmp_path = Path(tmp.name)

    actual = None
    cmd = ["pw-cat", "--playback"]
    if target_node is not None:
        cmd += ["--target", target_node]
    cmd += [str(tmp_path)]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + min(duration, 5.0)
        while time.monotonic() < deadline:
            time.sleep(0.2)
            if hw_file.exists():
                parsed = parse_hw_params(hw_file.read_text())
                if parsed is not None:
                    actual = parsed
                    break
            if proc.poll() is not None:
                break
        try:
            proc.wait(timeout=duration + 2.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    finally:
        tmp_path.unlink(missing_ok=True)

    if proc.returncode not in (0, None):
        stderr = (proc.stderr.read().decode(errors="replace") if proc.stderr else "").strip()
        hint = f"\n  pw-cat: {stderr}" if stderr else ""
        raise click.ClickException(f"pw-cat exited with status {proc.returncode}.{hint}")

    result = check_bit_perfect(expected_rate=target_rate, actual=actual)
    click.echo(result.reason)
    if not result.ok:
        sys.exit(1)


def _resolve_dac(dac_id: str) -> Dac:
    dacs = detect_dacs(include_all=True)
    if not dacs:
        raise click.ClickException("No playback-capable cards detected.")
    if dac_id.isdigit():
        index = int(dac_id)
        match = next((d for d in dacs if d.card_index == index), None)
    else:
        match = next((d for d in dacs if d.card_id == dac_id), None)
    if match is None:
        known = ", ".join(f"{d.card_index}={d.card_id}" for d in dacs)
        raise click.ClickException(f"No card matches {dac_id!r}. Known: {known}")
    return match


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
