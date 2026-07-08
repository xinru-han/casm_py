# -*- coding: utf-8 -*-
"""xlscrypt — 读取年鉴加密 xls/xlsx 的通用助手(Excel默认密码 VelvetSweatshop)。"""
import io


def open_xl(path, password='VelvetSweatshop'):
    """返回 xlrd Book(xls) 或 openpyxl Workbook(xlsx); 未加密文件直接打开。"""
    is_x = path.lower().endswith(('.xlsx', '.xlsm'))
    raw = open(path, 'rb').read()
    data = raw
    try:
        import msoffcrypto
        of = msoffcrypto.OfficeFile(io.BytesIO(raw))
        if of.is_encrypted():
            buf = io.BytesIO()
            of.load_key(password=password)
            of.decrypt(buf)
            data = buf.getvalue()
    except Exception:
        pass
    if is_x:
        import openpyxl
        return openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    import xlrd
    return xlrd.open_workbook(file_contents=data)


def sheet_rows(path, sheet=0, max_rows=None):
    """统一接口: 返回 list[list[cell值]]。"""
    wb = open_xl(path)
    if hasattr(wb, 'sheet_by_index'):
        s = wb.sheet_by_index(sheet)
        n = s.nrows if max_rows is None else min(max_rows, s.nrows)
        return [[s.cell_value(r, c) for c in range(s.ncols)] for r in range(n)]
    ws = wb.worksheets[sheet]
    rows = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if max_rows and i >= max_rows:
            break
        rows.append(list(row))
    return rows


if __name__ == '__main__':
    tests = [
        '/root/data/数据/其他宏观数据/中国税务年鉴2024/中国税务年鉴2024（EXCEL完美版）/1-3 全国税务部门组织税收收入分产业分税种情况（2023年）.xls',
        '/root/data/数据/其他宏观数据/中国住户调查年鉴2024/中国住户调查年鉴2024（excel）/1-2-4 城镇居民按收入五等份分组的人均可支配收入.xls',
    ]
    import glob
    tests += glob.glob('/root/data/数据/其他宏观数据/中国贸易外经统计年鉴2024/**/6-27*', recursive=True)
    for f in tests:
        try:
            rows = sheet_rows(f, max_rows=6)
            print('OK', f.split('/')[-1], '->', [str(x)[:12] for x in rows[3][:6]])
        except Exception as e:
            print('FAIL', f.split('/')[-1], type(e).__name__, str(e)[:60])
