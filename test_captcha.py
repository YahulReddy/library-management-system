from captcha.image import ImageCaptcha
import io

try:
    image = ImageCaptcha(width=280, height=90)
    data = image.generate('ABCD')
    print(f"Type of data: {type(data)}")
    
    if hasattr(data, 'read'):
        print("Data is a file-like object (e.g. BytesIO)")
    elif isinstance(data, bytes):
        print("Data is bytes")
    else:
        print("Data is something else")

except Exception as e:
    print(f"Error: {e}")
