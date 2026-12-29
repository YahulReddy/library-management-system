from captcha.image import ImageCaptcha

image = ImageCaptcha()
data = image.generate("TEST")
print(f"Position after generate: {data.tell()}")
data.seek(0, 2)
print(f"End Position: {data.tell()}")
