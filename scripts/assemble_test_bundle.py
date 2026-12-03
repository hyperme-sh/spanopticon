#!/usr/bin/env python3
"""Assemble a local OCI test bundle from existing artifacts; never publish or rebuild."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deployment import bundle as b
from deployment.artifact_files import blob_directory, new_output, open_regular, write_new


def assemble(metadata,compose,chart,repository,output):
    b.require(b.matches(b.REPOSITORY,repository),'Expected GHCR repository')
    b.keys(metadata,('schema','candidate','source_revision','components'),'assembly metadata')
    with new_output(output) as layout, blob_directory(layout, create=True) as blobs:
        return assemble_layout(metadata, compose, chart, repository, layout, blobs)


def read_input(path, limit):
    with open_regular(path) as stream:
        data = stream.read(limit + 1)
    b.require(len(data) <= limit, 'Bundle input exceeds size limit')
    return data


def input_path(directory, path):
    selected = path.absolute()
    b.require(selected.is_relative_to(directory) and selected.resolve(strict=True) == selected,
              'Bundle inputs must be real paths inside the working directory')
    return selected


def assemble_layout(metadata, compose, chart, repository, layout, blobs):
    def store(raw,media_type):
        b.require(0<len(raw)<=b.MAX_TOTAL,'Invalid input asset size')
        digest='sha256:'+hashlib.sha256(raw).hexdigest()
        b.write_blob(blobs, digest, raw)
        return {'mediaType':media_type,'digest':digest,'size':len(raw)}

    assets = {'compose': store(read_input(compose, b.MAX_TOTAL), b.ASSETS['compose']),
              'helm': store(read_input(chart, b.MAX_TOTAL), b.ASSETS['helm'])}
    bundle={**metadata,'deployment_assets':assets}
    raw=(json.dumps(bundle,sort_keys=True,indent=2)+'\n').encode()
    declaration=store(raw,b.BUNDLE)
    manifest={'schemaVersion':2,'mediaType':b.OCI,'artifactType':b.BUNDLE,
              'config':store(b'{}',b.EMPTY),'layers':[declaration,*assets.values()]}
    descriptor=store((json.dumps(manifest,sort_keys=True,indent=2)+'\n').encode(),b.OCI)
    reference=repository+'@'+descriptor['digest']
    lock = b.verify_blobs(blobs, reference)
    write_new(layout, 'deployment.lock.json', (json.dumps(lock, sort_keys=True, indent=2) + '\n').encode())
    write_new(layout, 'oci-layout', b'{"imageLayoutVersion":"1.0.0"}\n')
    index = {'schemaVersion': 2, 'manifests': [descriptor]}
    write_new(layout, 'index.json', (json.dumps(index, sort_keys=True) + '\n').encode())
    return reference


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('metadata','compose','chart','output'):parser.add_argument('--'+name,required=True,type=Path)
    parser.add_argument('--repository',required=True)
    args=parser.parse_args()
    try:
        directory = Path.cwd()
        raw = read_input(input_path(directory, args.metadata), b.MAX_METADATA)
        compose = input_path(directory, args.compose)
        chart = input_path(directory, args.chart)
        print(assemble(b.document(raw), compose, chart, args.repository, args.output))
    except (ValueError,OSError,TypeError,KeyError,RecursionError) as error:parser.exit(1,f'Assembly rejected: {error}\n')


if __name__=='__main__':main()
