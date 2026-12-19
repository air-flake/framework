import random
import string

def randomStr(length: int=8):
    return ''.join(random.choices(string.ascii_letters + string.digits, k=length))
