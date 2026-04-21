"""Klang CLI entry point."""

from __future__ import annotations

import click

from klang import __version__
from klang.core.detect import detect_dacs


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


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
