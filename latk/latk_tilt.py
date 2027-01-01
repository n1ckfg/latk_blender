# TILT BRUSH binary reader

# Copyright 2016 Google Inc. All Rights Reserved.
# 
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
# 
#         http://www.apache.org/licenses/LICENSE-2.0
# 
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Reads and writes .tilt files. The main export is 'class Tilt'."""
import base64

#__all__ = ('Tilt', 'Sketch', 'Stroke', 'ControlPoint', 'BadTilt', 'BadMetadata', 'MissingKey')

# Format characters are as for struct.pack/unpack, with the addition of
# '@' which is a 4-byte-length-prefixed data blob.
STROKE_EXTENSION_BITS = {
    0x1: ('flags', 'I'),
    0x2: ('scale', 'f'),
    'unknown': lambda bit: ('stroke_ext_%d' % math.log(bit, 2),
                                                    'I' if (bit & 0xffff) else '@')
}

STROKE_EXTENSION_BY_NAME = dict(
    (info[0], (bit, info[1]))
    for (bit, info) in STROKE_EXTENSION_BITS.items()
    if bit != 'unknown'
)

CONTROLPOINT_EXTENSION_BITS = {
    0x1: ('pressure', 'f'),
    0x2: ('timestamp', 'I'),
    'unknown': lambda bit: ('cp_ext_%d' % math.log(bit, 2), 'I')
}


#
# Internal utils
#


class memoized_property(object):
    """Modeled after @property, but runs the getter exactly once"""
    def __init__(self, fget):
        self.fget = fget
        self.name = fget.__name__

    def __get__(self, instance, owner):
        if instance is None:
            return None
        value = self.fget(instance)
        # Since this isn't a data descriptor (no __set__ method),
        # instance attributes take precedence over the descriptor.
        setattr(instance, self.name, value)
        return value


class binfile(object):
    # Helper for parsing
    def __init__(self, inf):
        self.inf = inf

    def read(self, n):
        return self.inf.read(n)

    def write(self, data):
        return self.inf.write(data)

    def read_length_prefixed(self):
        n, = self.unpack("<I")
        return self.inf.read(n)

    def write_length_prefixed(self, data):
        self.pack("<I", len(data))
        self.inf.write(data)

    def unpack(self, fmt):
        n = struct.calcsize(fmt)
        data = self.inf.read(n)
        return struct.unpack(fmt, data)

    def pack(self, fmt, *args):
        data = struct.pack(fmt, *args)
        return self.inf.write(data)

class BadTilt(Exception): pass
class BadMetadata(BadTilt): pass
class MissingKey(BadMetadata): pass

def validate_metadata(dct):
    def lookup(xxx_todo_changeme, key):
        (path, parent) = xxx_todo_changeme
        child_path = '%s.%s' % (path, key)
        if key not in parent:
            raise MissingKey('Missing %s' % child_path)
        return (child_path, parent[key])
    def check_string(xxx_todo_changeme1):
        (path, val) = xxx_todo_changeme1
        if not isinstance(val, str):
            raise BadMetadata('Not string: %s' % path)
    def check_float(xxx_todo_changeme2):
        (path, val) = xxx_todo_changeme2
        if not isinstance(val, (float, int)):
            raise BadMetadata('Not number: %s' % path)
    def check_array(xxx_todo_changeme3, desired_len=None, typecheck=None):
        (path, val) = xxx_todo_changeme3
        if not isinstance(val, (list, tuple)):
            raise BadMetadata('Not array: %s' % path)
        if desired_len and len(val) != desired_len:
            raise BadMetadata('Not length %d: %s' % (desired_len, path))
        if typecheck is not None:
            for i, child_val in enumerate(val):
                child_path = '%s[%s]' % (path, i)
                typecheck((child_path, child_val))
    def check_guid(xxx_todo_changeme4):
        (path, val) = xxx_todo_changeme4
        try:
            uuid.UUID(val)
        except Exception as e:
            raise BadMetadata('Not UUID: %s %s' % (path, e))
    def check_xform(pathval):
        check_array(lookup(pathval, 'position'), 3, check_float)
        check_array(lookup(pathval, 'orientation'), 4, check_float)

    root = ('metadata', dct)
    try: check_xform(lookup(root, 'ThumbnailCameraTransformInRoomSpace'))
    except MissingKey: pass
    try: check_xform(lookup(root, 'SceneTransformInRoomSpace'))
    except MissingKey: pass
    try: check_xform(lookup(root, 'CanvasTransformInSceneSpace'))
    except MissingKey: pass
    check_array(lookup(root, 'BrushIndex'), None, check_guid)
    check_guid(lookup(root, 'EnvironmentPreset'))
    if 'Authors' in dct:
        check_array(lookup(root, 'Authors'), None, check_string)


#
# External
#

import os
import math
import json
import uuid
import struct
import contextlib
from collections import defaultdict
import io

TILT_BRUSH_NAMES = {
    "d3f3b18a-da03-f694-b838-28ba8e749a98": "3D Printing Brush",
    "0e87b49c-6546-3a34-3a44-8a556d7d6c3e": "BlocksBasic",
    "232998f8-d357-47a2-993a-53415df9be10": "BlocksGem",
    "3d813d82-5839-4450-8ddc-8e889ecd96c7": "BlocksGlass",
    "22d4f434-23e4-49d9-a9bd-05798aa21e58": "Braid3",
    "eba3f993-f9a1-4d35-b84e-bb08f48981a4": "BubbleWand",
    "89d104cd-d012-426b-b5b3-bbaee63ac43c": "Bubbles",
    "61d2ef63-ed60-49b3-85fb-7267b7d234f2": "CandyCane",
    "700f3aa8-9a7c-2384-8b8a-ea028905dd8c": "CelVinyl",
    "fde6e778-0f7a-e584-38d6-89d44cee59f6": "Charcoal",
    "0f0ff7b2-a677-45eb-a7d6-0cd7206f4816": "ChromaticWave",
    "1161af82-50cf-47db-9706-0c3576d43c43": "CoarseBristles",
    "79168f10-6961-464a-8be1-57ed364c5600": "CoarseBristles",
    "1caa6d7d-f015-3f54-3a4b-8b5354d39f81": "Comet",
    "7ae1f880-a517-44a0-99f9-1cab654498c6": "ConcaveHull",
    "6a1cf9f9-032c-45ec-311e-a6680bee32e9": "DanceFloor",
    "c8313697-2563-47fc-832e-290f4c04b901": "DiamondHull",
    "30cb9af6-be41-4872-8f3e-cbff63fe3db8": "Digital",
    "4391aaaa-df73-4396-9e33-31e4e4930b27": "Disco",
    "d1d991f2-e7a0-4cf1-b328-f57e915e6260": "DotMarker",
    "6a1cf9f9-032c-45ec-9b1d-a6680bee30f7": "Dots",
    "f4a0550c-332a-4e1a-9793-b71508f4a454": "DoubleFlat",
    "0d3889f3-3ede-470c-8af4-f44813306126": "DoubleTaperedFlat",
    "0d3889f3-3ede-470c-8af4-de4813306126": "DoubleTaperedMarker",
    "492b36ff-b337-436a-ba5f-1e87ee86747e": "Drafting",
    "725f4c6a-6427-6524-29ab-da371924adab": "DryBrush",
    "3ca16e2f-bdcd-4da2-8631-dcef342f40f1": "DuctTape",
    "d0262945-853c-4481-9cbd-88586bed93cb": "DuctTape",
    "84d5bbb2-6634-8434-f8a7-681b576b4664": "DuctTapeGeometry",
    "f6e85de3-6dcc-4e7f-87fd-cee8c3d25d51": "Electricity",
    "02ffb866-7fb2-4d15-b761-1012cefb1360": "Embers",
    "0ad58bbd-42bc-484e-ad9a-b61036ff4ce7": "EnvironmentDiffuse",
    "d01d9d6c-9a61-4aba-8146-5891fafb013b": "EnvironmentDiffuseLightMap",
    "4391ffaa-df73-4396-9e33-31e4e4930b27": "FacetedTube",
    "d9cc5e99-ace1-4d12-96e0-4a7c18c99cfc": "Fairy",
    "a555b809-2017-46cb-ac26-e63173d8f45e": "Feather",
    "cb92b597-94ca-4255-b017-0e3f42f12f9e": "Fire",
    "53d753ef-083c-45e1-98e7-4459b4471219": "Fire2",
    "280c0a7a-aad8-416c-a7d2-df63d129ca70": "Flat",
    "2d35bcf0-e4d8-452c-97b1-3311be063130": "Flat",
    "55303bc4-c749-4a72-98d9-d23e68e76e18": "FlatDeprecated",
    "1b897b7e-9b76-425a-b031-a867c48df409": "Gouache",
    "4465b5ef-3605-bec4-2b3e-6b04508ddb6b": "Gouache",
    "99aafe96-1645-44cd-99bd-979bc6ef37c5": "Guts",
    "cf019139-d41c-4eb0-a1d0-5cf54b0a42f3": "Highlighter",
    "20a0bf1a-a96e-44e5-84ac-9823d2d65023": "HolidayTree",
    "6a1cf9f9-032c-45ec-9b6e-a6680bee32e9": "HyperGrid",
    "dce872c2-7b49-4684-b59b-c45387949c5c": "Hypercolor",
    "e8ef32b1-baa8-460a-9c2c-9cf8506794f5": "Hypercolor",
    "2f212815-f4d3-c1a4-681a-feeaf9c6dc37": "Icing",
    "c0012095-3ffd-4040-8ee1-fc180d346eaa": "Ink",
    "f5c336cf-5108-4b40-ade9-c687504385ab": "Ink",
    "7c972c27-d3c2-8af4-7bf8-5d9db8f0b7bb": "InkGeometry",
    "f8ba3d18-01fc-4d7b-b2d9-b99d10b8e7cf": "KeijiroTube",
    "1cf94f63-f57a-4a1a-ad14-295af4f5ab5c": "Lacewing",
    "ddda8745-4bb5-ac54-88b6-d1480370583e": "LeakyPen",
    "ea19de07-d0c0-4484-9198-18489a3c1487": "Leaves",
    "7259cce5-41c1-ec74-c885-78af28a31d95": "Leaves2",
    "2241cd32-8ba2-48a5-9ee7-2caef7e9ed62": "Light",
    "4391aaaa-df81-4396-9e33-31e4e4930b27": "LightWire",
    "d381e0f5-3def-4a0d-8853-31e9200bcbda": "Lofted",
    "c5da2e70-a6e4-63a4-898c-5cfedef09c97": "Lofted (Hue Shift)",
    "c86c058d-1bda-2e94-08db-f3d6a96ac4a1": "Marbled Rainbow",
    "429ed64a-4e97-4466-84d3-145a861ef684": "Marker",
    "79348357-432d-4746-8e29-0e25c112e3aa": "MatteHull",
    "f28c395c-a57d-464b-8f0b-558c59478fa3": "Muscle",
    "8e58ceea-7830-49b4-aba9-6215104ab52a": "MylarTube",
    "b2ffef01-eaaa-4ab5-aa64-95a2c4f5dbc6": "NeonPulse",
    "c515dad7-4393-4681-81ad-162ef052241b": "OilPaint",
    "f72ec0e7-a844-4e38-82e3-140c44772699": "OilPaint",
    "759f1ebd-20cd-4720-8d41-234e0da63716": "Paper",
    "f1114e2e-eb8d-4fde-915a-6e653b54e9f5": "Paper",
    "f86a096c-2f4f-4f9d-ae19-81b99f2944e0": "PbrTemplate",
    "19826f62-42ac-4a9e-8b77-4231fbd0cfbf": "PbrTransparentTemplate",
    "e0abbc80-0f80-e854-4970-8924a0863dcc": "Petal",
    "c33714d1-b2f9-412e-bd50-1884c9d46336": "Plasma",
    "abfbb2aa-70b4-4a5c-8126-8eedda2b3628": "Race",
    "03a529e1-f519-3dd4-582d-2d5cd92c3f4f": "Rain",
    "ad1ad437-76e2-450d-a23a-e17f8310b960": "Rainbow",
    "a8147ce1-005e-abe4-88e8-09a1eaadcc89": "Rising Bubbles",
    "faaa4d44-fcfb-4177-96be-753ac0421ba3": "ShinyHull",
    "f0a2298a-be80-432c-9fee-a86dcc06f4f9": "SingleSided",
    "70d79cca-b159-4f35-990c-f02193947fe8": "Smoke",
    "355b3579-bf1d-4ff5-a200-704437fe684b": "SmoothHull",
    "d902ed8b-d0d1-476c-a8de-878a79e3a34c": "Snow",
    "2b65cd94-9259-4f10-99d2-d54b6664ac33": "Snowflake",
    "accb32f5-4509-454f-93f8-1df3fd31df1b": "SoftHighlighter",
    "bdf65db2-1fb7-4202-b5e0-c6b5e3ea851e": "Space",
    "50e99447-3861-05f4-697d-a1b96e771b98": "Sparks",
    "cf7f0059-7aeb-53a4-2b67-c83d863a9ffa": "Spikes",
    "7a1c8107-50c5-4b70-9a39-421576d6617e": "Splatter",
    "8dc4a70c-d558-4efd-a5ed-d4e860f40dc3": "Splatter",
    "2e03b1bf-3ebd-4609-9d7e-f4cafadc4dfa": "SquarePaper",
    "0eb4db27-3f82-408d-b5a1-19ebd7d5b711": "Stars",
    "44bb800a-fbc3-4592-8426-94ecb05ddec3": "Streamers",
    "0077f88c-d93a-42f3-b59b-b31c50cdb414": "Taffy",
    "b468c1fb-f254-41ed-8ec9-57030bc5660c": "TaperedFlat",
    "c8ccb53d-ae13-45ef-8afb-b730d81394eb": "TaperedFlat",
    "3d9755da-56c7-7294-9b1d-5ec349975f52": "TaperedHueShift",
    "d90c6ad8-af0f-4b54-b422-e0f92abe1b3c": "TaperedMarker",
    "1a26b8c0-8a07-4f8a-9fac-d2ef36e0cad0": "TaperedMarker_Flat",
    "9568870f-8594-60f4-1b20-dfbc8a5eac0e": "TaperedWire",
    "39ee7377-7a9e-47a7-a0f8-0c77712f75d3": "ThickGeometry",
    "75b32cf0-fdd6-4d89-a64b-e2a00b247b0f": "ThickPaint",
    "fdf0326a-c0d1-4fed-b101-9db0ff6d071f": "ThickPaint",
    "4391385a-df73-4396-9e33-31e4e4930b27": "Toon",
    "c1c9b26d-673a-4dc6-b373-51715654ab96": "TubeAdditive",
    "9871385a-df73-4396-9e33-31e4e4930b27": "TubeToonInverted",
    "a8fea537-da7c-4d4b-817f-24f074725d6d": "UnlitHull",
    "d229d335-c334-495a-a801-660ac8a87360": "VelvetInk",
    "10201aa3-ebc2-42d8-84b7-2e63f6eeb8ab": "Waveform",
    "d120944d-772f-4062-99c6-46a6f219eeaf": "WaveformFFT",
    "6a1cf9f9-032c-45ec-9b6e-a6680bee30f7": "WaveformParticles",
    "0f5820df-cb6b-4a6c-960e-56e4c8000eda": "WaveformTube",
    "b67c0e81-ce6d-40a8-aeb0-ef036b081aa3": "WetPaint",
    "dea67637-cd1a-27e4-c9b1-52f4bbcb84e5": "WetPaint",
    "5347acf0-a8e2-47b6-8346-30c70719d763": "WigglyGraphite",
    "e814fef1-97fd-7194-4a2f-50c2bb918be2": "WigglyGraphite",
    "7136a729-1aab-bd24-f8b2-ca88b6adfb67": "Wind",
    "4391385a-cf83-4396-9e33-31e4e4930b27": "Wire",
    "62fef968-e842-3224-4a0e-1fdb7cfb745c": "Wire (Lit)",
    "2c1a6a63-6552-4d23-86d7-58f6fba8581b": "Wireframe",
}


def get_tilt_brush_name(brush_id):
    if brush_id is None:
        return None
    key = str(brush_id).strip()
    if not key:
        return None
    return TILT_BRUSH_NAMES.get(key.lower(), key)

class Tilt(object):
    """Class representing a .tilt file. Attributes:
        .sketch         A tilt.Sketch instance. NOTE: this is read lazily.
        .metadata     A dictionary of data.

    To modify the sketch, see XXX.
    To modify the metadata, see mutable_metadata()."""
    @staticmethod
    @contextlib.contextmanager
    def as_directory(tilt_file):
        """Temporarily convert *tilt_file* to directory format."""
        if os.path.isdir(tilt_file):
            yield Tilt(tilt_file)
        else:
            import tiltbrush.unpack as unpack
            compressed = unpack.convert_zip_to_dir(tilt_file)
            try:
                yield Tilt(tilt_file)
            finally:
                unpack.convert_dir_to_zip(tilt_file, compressed)

    @staticmethod
    def iter(directory):
        for r,ds,fs in os.walk(directory):
            for f in ds+fs:
                if f.endswith('.tilt'):
                    try:
                        yield Tilt(os.path.join(r,f))
                    except BadTilt:
                        pass

    def __init__(self, filename):
        self.filename = filename
        self._sketch = None                    # lazily-loaded
        self.metadata = {}
        try:
            with self.subfile_reader('metadata.json') as inf:
                self.metadata = json.load(inf)
        except Exception as e:
            print('WARNING: Could not read metadata.json: %s' % e)

    def get_brush_name(self, brush_idx):
        brush_index = self.metadata.get('BrushIndex', []) if isinstance(self.metadata, dict) else []
        if isinstance(brush_idx, int) and 0 <= brush_idx < len(brush_index):
            name = get_tilt_brush_name(brush_index[brush_idx])
            if name:
                return name
        return "Brush_%s" % brush_idx

    def write_sketch(self):
        if False:
            # Recreate BrushIndex. Not tested and not strictly necessary, so not enabled
            old_index_to_brush = list(self.metadata['BrushIndex'])
            old_brushes = set( old_index_to_brush )
            new_brushes = set( old_index_to_brush[s.brush_idx] for s in self.sketch.strokes )
            if old_brushes != new_brushes:
                new_index_to_brush = sorted(new_brushes)
                brush_to_new_index = dict( (b, i) for (i, b) in enumerate(new_index_to_brush) )
                old_index_to_new_index = list(map(brush_to_new_index.get, old_index_to_brush))
                for stroke in self.sketch.strokes:
                    stroke.brush_idx = brush_to_new_index[old_index_to_brush[stroke.brush_idx]]
                with self.mutable_metadata() as dct:
                    dct['BrushIndex'] = new_index_to_brush

        self.sketch.write(self)

    @contextlib.contextmanager
    def subfile_reader(self, subfile):
        if os.path.isdir(self.filename):
            with open(os.path.join(self.filename, subfile), 'rb') as inf:
                yield inf
        else:
            from zipfile import ZipFile
            with ZipFile(self.filename, 'r') as inzip:
                with inzip.open(subfile) as inf:
                    yield inf

    @contextlib.contextmanager
    def subfile_writer(self, subfile):
        # Kind of a large hammer, but it works
        if os.path.isdir(self.filename):
            with open(os.path.join(self.filename, subfile), 'wb') as outf:
                yield outf
        else:
            with Tilt.as_directory(self.filename) as tilt2:
                with tilt2.subfile_writer(subfile) as outf:
                    yield outf

    @contextlib.contextmanager
    def mutable_metadata(self):
        """Return a mutable copy of the metadata.
        When the context manager exits, the updated metadata will
        validated and written to disk."""
        import copy
        mutable_dct = copy.deepcopy(self.metadata)
        yield mutable_dct
        validate_metadata(mutable_dct)
        if self.metadata != mutable_dct:
            # Copy into self.metadata, preserving topmost reference
            for k in list(self.metadata.keys()):
                del self.metadata[k]
            for k,v in mutable_dct.items():
                self.metadata[k] = copy.deepcopy(v)
                
            new_contents = json.dumps(
                mutable_dct, ensure_ascii=True, allow_nan=False,
                indent=2, sort_keys=True, separators=(',', ': '))
            with self.subfile_writer('metadata.json') as outf:
                outf.write(new_contents)

    @memoized_property
    def sketch(self):
        # Would be slightly more consistent semantics to do the data read
        # in __init__, and parse it here; but this is probably good enough.
        return Sketch(self)

def _make_ext_reader(ext_bits, ext_mask):
    """Helper for Stroke and ControlPoint parsing.
    Returns:
    - function reader(file) -> list<extension values>
    - function writer(file, values)
    - dict mapping extension_name -> extension_index
    """
    infos = []
    while ext_mask:
        bit = ext_mask & ~(ext_mask-1)
        ext_mask = ext_mask ^ bit
        try: info = ext_bits[bit]
        except KeyError: info = ext_bits['unknown'](bit)
        infos.append(info)

    if len(infos) == 0:
        return (lambda f: [], lambda f,vs: None, {})

    fmt = '<' + ''.join(info[1] for info in infos)
    names = [info[0] for info in infos]
    if '@' in fmt:
        # struct.unpack isn't general enough to do the job
        #print(fmt, names, infos)
        fmts = ['<'+info[1] for info in infos]
        def reader(f, fmts=fmts):
            values = [None] * len(fmts)
            for i,fmt in enumerate(fmts):
                if fmt == '<@':
                    nbytes, = struct.unpack('<I', f.read(4))
                    values[i] = f.read(nbytes)
                else:
                    values[i], = struct.unpack(fmt, f.read(4))
    else:
        def reader(f, fmt=fmt, nbytes=len(infos)*4):
            values = list(struct.unpack(fmt, f.read(nbytes)))
            return values

    def writer(f, values, fmt=fmt):
        return f.write(struct.pack(fmt, *values))

    lookup = dict( (name,i) for (i,name) in enumerate(names) )
    return reader, writer, lookup

def _make_stroke_ext_reader(ext_mask, memo={}):
    try:
        ret = memo[ext_mask]
    except KeyError:
        ret = memo[ext_mask] = _make_ext_reader(STROKE_EXTENSION_BITS, ext_mask)
    return ret

def _make_cp_ext_reader(ext_mask, memo={}):
    try:
        ret = memo[ext_mask]
    except KeyError:
        ret = memo[ext_mask] = _make_ext_reader(CONTROLPOINT_EXTENSION_BITS, ext_mask)
    return ret


class Sketch(object):
    """Stroke data from a .tilt file. Attributes:
        .strokes        List of tilt.Stroke instances
        .filename     Filename if loaded from file, but usually None
        .header         Opaque header data"""
    def __init__(self, source):
        """source is either a file name, a file-like instance, or a Tilt instance."""
        if isinstance(source, Tilt):
            with source.subfile_reader('data.sketch') as inf:
                self.filename = None
                self._parse(binfile(inf))
        elif hasattr(source, 'read'):
            self.filename = None
            self._parse(binfile(source))
        else:
            self.filename = source
            with file(source, 'rb') as inf:
                self._parse(binfile(inf))

    def write(self, destination):
        """destination is either a file name, a file-like instance, or a Tilt instance."""
        tmpf = io.StringIO()
        self._write(binfile(tmpf))
        data = tmpf.getvalue()

        if isinstance(destination, Tilt):
            with destination.subfile_writer('data.sketch') as outf:
                outf.write(data)
        elif hasattr(destination, 'write'):
            destination.write(data)
        else:
            with file(destination, 'wb') as outf:
                outf.write(data)

    def _parse(self, b):
        # b is a binfile instance
        # mutates self
        self.header = list(b.unpack("<3I"))
        self.additional_header = b.read_length_prefixed()
        (num_strokes, ) = b.unpack("<i")
        assert 0 <= num_strokes < 300000, num_strokes
        self.strokes = [Stroke.from_file(b) for i in range(num_strokes)]

    def _write(self, b):
        # b is a binfile instance.
        b.pack("<3I", *self.header)
        b.write_length_prefixed(self.additional_header)
        b.pack("<i", len(self.strokes))
        for stroke in self.strokes:
            stroke._write(b)


class Stroke(object):
    """Data for a single stroke from a .tilt file. Attributes:
        .brush_idx            Index into Tilt.metadata['BrushIndex']; tells you the brush GUID
        .brush_color        RGBA color, as 4 floats in the range [0, 1]
        .brush_size         Brush size, in decimeters, as a float. Multiply by
                                        get_stroke_extension('scale') to get a true size.
        .controlpoints    List of tilt.ControlPoint instances.

        .flags                    Wrapper around get/set_stroke_extension('flags')
        .scale                    Wrapper around get/set_stroke_extension('scale')

    Also see has_stroke_extension(), get_stroke_extension()."""
    @classmethod
    def from_file(cls, b):
        inst = cls()
        inst._parse(b)
        return inst

    def clone(self):
        """Returns a deep copy of the stroke."""
        inst = self.shallow_clone()
        inst.controlpoints = list(map(ControlPoint.clone, inst.controlpoints))
        return inst

    def __getattr__(self, name):
        if name in STROKE_EXTENSION_BY_NAME:
            try:
                return self.get_stroke_extension(name)
            except LookupError:
                raise AttributeError("%s (extension attribute)" % name)
        return super(Stroke, self).__getattr__(name)

    def __setattr__(self, name, value):
        if name in STROKE_EXTENSION_BY_NAME:
            return self.set_stroke_extension(name, value)
        return super(Stroke, self).__setattr__(name, value)

    def __delattr__(self, name):
        if name in STROKE_EXTENSION_BY_NAME:
            try:
                self.delete_stroke_extension(name)
                return
            except LookupError:
                raise AttributeError("%s (extension attribute)" % name)
        return super(Stroke, self).__delattr__(name)

    def shallow_clone(self):
        """Clone everything but the control points themselves."""
        inst = self.__class__()
        for attr in ('brush_idx', 'brush_color', 'brush_size', 'stroke_mask', 'cp_mask',
                                 'stroke_ext_writer', 'stroke_ext_lookup', 'cp_ext_writer', 'cp_ext_lookup'):
            setattr(inst, attr, getattr(self, attr))
        inst.extension = list(self.extension)
        inst.controlpoints = list(self.controlpoints)
        return inst

    def _parse(self, b):
        # b is a binfile instance
        (self.brush_idx, ) = b.unpack("<i")
        self.brush_color = b.unpack("<4f")
        (self.brush_size, self.stroke_mask, self.cp_mask) = b.unpack("<fII")
        stroke_ext_reader, self.stroke_ext_writer, self.stroke_ext_lookup = \
                _make_stroke_ext_reader(self.stroke_mask)
        self.extension = stroke_ext_reader(b)

        cp_ext_reader, self.cp_ext_writer, self.cp_ext_lookup = \
                _make_cp_ext_reader(self.cp_mask)
        
        (num_cp, ) = b.unpack("<i")
        assert num_cp < 10000, num_cp

        # Read the raw data up front, but parse it lazily
        bytes_per_cp = 4 * (3 + 4 + len(self.cp_ext_lookup))
        self._controlpoints = (cp_ext_reader, num_cp, b.inf.read(num_cp * bytes_per_cp))

    @memoized_property
    def controlpoints(self):
        (cp_ext_reader, num_cp, raw_data) = self.__dict__.pop('_controlpoints')
        b = binfile(io.BytesIO(raw_data))
        return [ControlPoint.from_file(b, cp_ext_reader) for i in range(num_cp)]

    def has_stroke_extension(self, name):
        """Returns true if this stroke has the requested extension data.
        
        The current stroke extensions are:
            scale         Non-negative float. The size of the player when making this stroke.
                                Multiply this by the brush size to get a true stroke size."""
        return name in self.stroke_ext_lookup

    def get_stroke_extension(self, name):
        """Returns the requested extension stroke data.
        Raises LookupError if it doesn't exist."""
        idx = self.stroke_ext_lookup[name]
        return self.extension[idx]

    def set_stroke_extension(self, name, value):
        """Sets stroke extension data.
        This method can be used to add extension data."""
        idx = self.stroke_ext_lookup.get(name, None)
        if idx is not None:
            self.extension[idx] = value
        else:
            # Convert from idx->value to name->value
            name_to_value = dict( (name, self.extension[idx])
                                                        for (name, idx) in self.stroke_ext_lookup.items() )
            name_to_value[name] = value

            bit, exttype = STROKE_EXTENSION_BY_NAME[name]
            self.stroke_mask |= bit
            _, self.stroke_ext_writer, self.stroke_ext_lookup = \
                    _make_stroke_ext_reader(self.stroke_mask)
            
            # Convert back to idx->value
            self.extension = [None] * len(self.stroke_ext_lookup)
            for (name, idx) in self.stroke_ext_lookup.items():
                self.extension[idx] = name_to_value[name]
                                                                                                                    
    def delete_stroke_extension(self, name):
        """Remove stroke extension data.
        Raises LookupError if it doesn't exist."""
        idx = self.stroke_ext_lookup[name]

        # Convert from idx->value to name->value
        name_to_value = dict( (name, self.extension[idx])
                                                    for (name, idx) in self.stroke_ext_lookup.items() )
        del name_to_value[name]

        bit, exttype = STROKE_EXTENSION_BY_NAME[name]
        self.stroke_mask &= ~bit
        _, self.stroke_ext_writer, self.stroke_ext_lookup = \
                _make_stroke_ext_reader(self.stroke_mask)

        # Convert back to idx->value
        self.extension = [None] * len(self.stroke_ext_lookup)
        for (name, idx) in self.stroke_ext_lookup.items():
            self.extension[idx] = name_to_value[name]

    def has_cp_extension(self, name):
        """Returns true if control points in this stroke have the requested extension data.
        All control points in a stroke are guaranteed to use the same set of extensions.

        The current control point extensions are:
            timestamp                 In seconds
            pressure                    From 0 to 1"""
        return name in self.cp_ext_lookup

    def get_cp_extension(self, cp, name):
        """Returns the requested extension data, or raises LookupError if it doesn't exist."""
        idx = self.cp_ext_lookup[name]
        return cp.extension[idx]

    def _write(self, b):
        b.pack("<i", self.brush_idx)
        b.pack("<4f", *self.brush_color)
        b.pack("<fII", self.brush_size, self.stroke_mask, self.cp_mask)
        self.stroke_ext_writer(b, self.extension)
        b.pack("<i", len(self.controlpoints))
        for cp in self.controlpoints:
            cp._write(b, self.cp_ext_writer)


class ControlPoint(object):
    """Data for a single control point from a stroke. Attributes:
        .position        Position as 3 floats. Units are decimeters.
        .orientation Orientation of controller as a quaternion (x, y, z, w)."""
    @classmethod
    def from_file(cls, b, cp_ext_reader):
        # b is a binfile instance
        # reader reads controlpoint extension data from the binfile
        inst = cls()
        inst.position = list(b.unpack("<3f"))
        inst.orientation = list(b.unpack("<4f"))
        inst.extension = cp_ext_reader(b)
        return inst

    def clone(self):
        inst = self.__class__()
        for attr in ('position', 'orientation', 'extension'):
            setattr(inst, attr, list(getattr(self, attr)))
        return inst

    def _write(self, b, cp_ext_writer):
        p = self.position; o = self.orientation
        b.pack("<7f", p[0], p[1], p[2], o[0], o[1], o[2], o[3])
        cp_ext_writer(b, self.extension)


def tiltBrushJson_Grouper(n, iterable, fillvalue=None):
  """grouper(3, 'ABCDEFG', 'x') --> ABC DEF Gxx"""
  args = [iter(iterable)] * n
  return zip_longest(fillvalue=fillvalue, *args)

def tiltBrushJson_DecodeData(obj, dataType="v"):
    '''    
    VERTEX_ATTRIBUTES = [
        # Attribute name, type code
        ('v',  'f', None),
        ('n',  'f', 3),
        ('uv0','f', None),
        ('uv1','f', None),
        ('c',  'I', 1),
        ('t',  'f', 4),
    ]
    '''
    if (dataType=="v" or dataType=="n" or dataType=="t"):
        typeChar = "f"
    elif (dataType=="c"):
        typeChar = "I"

    num_verts = 1
    empty = None
    data_grouped = []
    
    data_bytes = base64.b64decode(obj)
    fmt = "<%d%c" % (len(data_bytes) / 4, typeChar)
    data_words = struct.unpack(fmt, data_bytes)
    
    if (dataType=="v" or dataType=="n"):
        num_verts = len(data_words) / 3
    elif (dataType=="t"):
        num_verts = len(data_words) / 4

    if (len(data_words) % num_verts != 0):
        return None
    else: 
        stride_words = int(len(data_words) / num_verts)
        if stride_words > 1:
            data_grouped = list(tiltBrushJson_Grouper(stride_words, data_words))
        else:
            data_grouped = list(data_words)

        if (dataType == "c"):
            for i in range(0, len(data_grouped)):
                data_grouped[i] = rgbIntToTuple(data_grouped[i][0], normalized=True)

        return(data_grouped)

