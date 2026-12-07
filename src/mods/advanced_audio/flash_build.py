from struct import pack, unpack_from
from zlib import compress, decompress


HOOKS = {
    b"SettingsWindowUI": b"attach",
    b"SoundCommonFormUI": b"setNativeRanges",
}


def varint(value):
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


class Reader:
    def __init__(self, data, pos=0):
        self.data = data
        self.pos = pos

    def byte(self):
        value = self.data[self.pos]
        self.pos += 1
        return value

    def var(self):
        value = 0
        for shift in range(0, 35, 7):
            part = self.byte()
            value |= (part & 127) << shift
            if part < 128:
                return value
        raise ValueError("Invalid ABC variable integer")

    def chars(self):
        size = self.var()
        start = self.pos
        self.pos += size
        return self.data[start:self.pos]

    def skip_vars(self, count):
        for _ in range(count):
            self.var()

    def skip_traits(self):
        for _ in range(self.var()):
            self.var()
            flags = self.byte()
            kind = flags & 15
            if kind in (0, 6):
                self.skip_vars(2)
                if self.var():
                    self.byte()
            elif kind in (1, 2, 3, 4, 5):
                self.skip_vars(2)
            else:
                raise ValueError("Unknown ABC trait")
            if flags & 0x40:
                self.skip_vars(self.var())


def swf_body(swf):
    if swf[:3] == b"CWS":
        body = decompress(swf[8:])
    elif swf[:3] == b"FWS":
        body = swf[8:]
    else:
        raise ValueError("Unsupported SWF signature")
    header_size = (5 + 4 * (body[0] >> 3) + 7) // 8 + 4
    return body[:header_size], body[header_size:]


def tags(data):
    cursor = 0
    while cursor < len(data):
        field, = unpack_from("<H", data, cursor)
        tag, length = field >> 6, field & 63
        cursor += 2
        if length == 63:
            length, = unpack_from("<I", data, cursor)
            cursor += 4
        if cursor + length > len(data):
            raise ValueError("Truncated SWF tag")
        yield tag, data[cursor:cursor + length]
        cursor += length


def make_tag(tag, body):
    if len(body) < 63:
        return pack("<H", tag << 6 | len(body)) + body
    return pack("<HI", tag << 6 | 63, len(body)) + body


def pool_start(reader):
    begin = reader.pos
    count = reader.var()
    current = max(1, count)
    return begin, reader.pos, current


def name_pool(reader):
    start, values, count = pool_start(reader)
    names = [None]
    for _ in range(1, count):
        kind = reader.byte()
        if kind in (7, 13):
            names.append((reader.var(), reader.var()))
            continue
        names.append(None)
        if kind in (9, 14):
            reader.skip_vars(2)
        elif kind in (15, 16, 27, 28):
            reader.skip_vars(1)
        elif kind == 29:
            reader.var()
            reader.skip_vars(reader.var())
        elif kind not in (17, 18):
            raise ValueError("Unknown ABC name kind")
    return start, values, count, names


def hook_constructors(abc):
    if abc[:4] != b"\x10\x00\x2e\x00":
        raise ValueError("Unsupported settings ABC version")
    reader = Reader(abc, 4)
    reader.skip_vars(max(0, reader.var() - 1))
    reader.skip_vars(max(0, reader.var() - 1))
    doubles = reader.var()
    reader.pos += 8 * max(0, doubles - 1)
    str_start, str_values, str_count = pool_start(reader)
    strings = [b""] + [reader.chars() for _ in range(1, str_count)]
    str_end = reader.pos
    namespaces = [None] + [(reader.byte(), reader.var()) for _ in range(1, reader.var())]
    for _ in range(1, reader.var()):
        reader.skip_vars(reader.var())
    name_start, name_values, name_count, names = name_pool(reader)
    name_end = reader.pos
    for _ in range(reader.var()):
        params = reader.var()
        reader.skip_vars(params + 2)
        flags = reader.byte()
        if flags & 8:
            for _ in range(reader.var()):
                reader.var()
                reader.byte()
        if flags & 128:
            reader.skip_vars(params)
    for _ in range(reader.var()):
        reader.var()
        reader.skip_vars(reader.var() * 2)
    class_count = reader.var()
    methods = {}
    for _ in range(class_count):
        name = names[reader.var()]
        reader.var()
        if reader.byte() & 8:
            reader.var()
        reader.skip_vars(reader.var())
        index = reader.var()
        if name and strings[name[1]] in HOOKS:
            class_name = strings[name[1]]
            methods[index] = class_name
        reader.skip_traits()
    if not methods:
        return abc, set()
    for _ in range(class_count):
        reader.var()
        reader.skip_traits()
    public = next(i for i, ns in enumerate(namespaces) if ns and ns[0] == 0x16 and not strings[ns[1]])
    additions = [b"AudioMixerMount", *(HOOKS[name] for name in methods.values())]
    added_strings = b"".join(varint(len(name)) + name for name in additions)
    added_names = b"".join(b"\x07" + varint(public) + varint(str_count + i) for i in range(len(additions)))
    hook_names = {index: name_count + i for i, index in enumerate(methods, 1)}
    replacements = [
        (str_start, str_end, varint(str_count + len(additions)) + abc[str_values:str_end] + added_strings),
        (name_start, name_end, varint(name_count + len(additions)) + abc[name_values:name_end] + added_names),
    ]
    found = set()
    for _ in range(reader.var()):
        reader.var()
        reader.skip_traits()
    for _ in range(reader.var()):
        index = reader.var()
        stack_offset = reader.pos
        stack = reader.var()
        stack_end = reader.pos
        reader.skip_vars(3)
        size_offset = reader.pos
        size = reader.var()
        body_offset = reader.pos
        reader.pos += size
        body_end = reader.pos
        exceptions = reader.var()
        if index not in methods:
            reader.skip_vars(exceptions * 5)
            reader.skip_traits()
            continue
        code = abc[body_offset:body_end]
        if exceptions or not code.startswith(b"\xd0\x30\xd0\x49\x00") or code[-1:] != b"\x47":
            raise ValueError("Unexpected settings constructor bytecode")
        call = b"\x60" + varint(name_count) + b"\xd0\x4f" + varint(hook_names[index]) + b"\x01"
        code = code[:-1] + call + code[-1:]
        replacements.append((stack_offset, body_end, varint(max(stack, 2)) + abc[stack_end:size_offset]
                             + varint(len(code)) + code))
        found.add(methods[index])
        reader.skip_traits()
    if found != set(methods.values()):
        raise ValueError("A settings constructor has no method body")
    for start, end, value in sorted(replacements, reverse=True):
        abc = abc[:start] + value + abc[end:]
    return abc, found


def integrate(stock, library):
    header, body = swf_body(stock)
    _, library_body = swf_body(library)
    helper = [data for tag, data in tags(library_body) if tag == 82 and b"AudioMixerMount" in data]
    if len(helper) != 1:
        raise ValueError("Expected a single compiled mixer class")
    offset = helper[0].index(b"\0", 4) + 1
    helper_tag = make_tag(82, pack("<I", 1) + b"ua.advanced_audio\0" + helper[0][offset:])
    result = [header]
    patched = set()
    for tag, data in tags(body):
        if tag == 82 and any(name in data for name in HOOKS):
            offset = data.index(b"\0", 4) + 1
            abc, changed = hook_constructors(data[offset:])
            if changed:
                if patched & changed:
                    raise ValueError("Conflicting native settings classes")
                if not patched:
                    result.append(helper_tag)
                patched.update(changed)
                data = data[:offset] + abc
        result.append(make_tag(tag, data))
    if patched != HOOKS.keys():
        raise ValueError("Native settings classes were not both found")
    body = b"".join(result)
    return b"CWS" + stock[3:4] + pack("<I", len(body) + 8) + compress(body, 6)
