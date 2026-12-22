def parse_bin_file(file_path):
    with open(file_path, 'rb') as f:
        data = f.read()
    
    # 假設每行是一組 8 bytes
    lines = [data[i:i+8] for i in range(0, len(data), 4)]
    
    parsed = []
    for line in lines:
        if len(line) >= 2:  # 確認該行有足夠的位元組數
            status = bool(line[0])  # 解析第二個 byte
            parsed.append(status)
    
    return parsed

# 使用方式
file_path = 'phone_smoke.bin'
control_status = parse_bin_file(file_path)
print("Control statuses:", control_status)

