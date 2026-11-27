"""极简 ASAR 读写库（纯 Python 标准库，无需 Node.js）。

ASAR 格式：
  [0:4]   uint32 = 4                  (size pickle 的 payload 长度)
  [4:8]   uint32 = header_pickle_size
  [8:12]  uint32 = header pickle payload 长度
  [12:16] uint32 = JSON 字符串长度
  [16:..] JSON 头（按 4 字节对齐填充）
  之后为文件数据区，偏移基址 = 8 + header_pickle_size
"""
import hashlib
import json
import struct

BLOCK_SIZE = 4 * 1024 * 1024


class Asar:
    def __init__(self, path):
        self.path = path
        with open(path, 'rb') as f:
            _, header_size, _, json_len = struct.unpack('<IIII', f.read(16))
            self.header_json = f.read(json_len)
            self.header = json.loads(self.header_json)
            self.base = 8 + header_size
        self._overrides = {}

    # ---------- 读取 ----------
    def _node(self, path):
        node = self.header
        for part in path.strip('/').split('/'):
            node = node['files'][part]
        return node

    def entries(self, node=None, prefix=''):
        node = node or self.header
        for name, child in node.get('files', {}).items():
            p = prefix + '/' + name
            if 'files' in child:
                yield from self.entries(child, p)
            else:
                yield p, child

    def read(self, path):
        if path in self._overrides:
            return self._overrides[path]
        info = self._node(path)
        if info.get('unpacked'):
            raise ValueError('file is unpacked: ' + path)
        with open(self.path, 'rb') as f:
            f.seek(self.base + int(info['offset']))
            return f.read(int(info['size']))

    def header_sha256(self):
        return hashlib.sha256(self.header_json).hexdigest()

    # ---------- 修改 ----------
    def write(self, path, data: bytes):
        self._node(path)  # 确认存在
        self._overrides[path] = data

    def save(self, out_path):
        """按原始偏移顺序重新排布数据区并写出新的 asar，返回新头部 JSON 的 sha256。"""
        files = [(p, info) for p, info in self.entries()
                 if not info.get('unpacked') and 'link' not in info]
        files.sort(key=lambda x: int(x[1]['offset']))
        blobs = []
        offset = 0
        with open(self.path, 'rb') as f:
            for p, info in files:
                if p in self._overrides:
                    data = self._overrides[p]
                    info['size'] = len(data)
                    info['integrity'] = integrity(data)
                else:
                    f.seek(self.base + int(info['offset']))
                    data = f.read(int(info['size']))
                info['offset'] = str(offset)
                offset += len(data)
                blobs.append(data)

        hjson = json.dumps(self.header, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
        pad = (4 - len(hjson) % 4) % 4
        payload = struct.pack('<I', len(hjson)) + hjson + b'\0' * pad
        header_pickle = struct.pack('<I', len(payload)) + payload
        size_pickle = struct.pack('<II', 4, len(header_pickle))
        with open(out_path, 'wb') as g:
            g.write(size_pickle)
            g.write(header_pickle)
            for b in blobs:
                g.write(b)
        return hashlib.sha256(hjson).hexdigest()


def integrity(data: bytes):
    blocks = [hashlib.sha256(data[i:i + BLOCK_SIZE]).hexdigest()
              for i in range(0, max(len(data), 1), BLOCK_SIZE)]
    return {'algorithm': 'SHA256', 'hash': hashlib.sha256(data).hexdigest(),
            'blockSize': BLOCK_SIZE, 'blocks': blocks}
