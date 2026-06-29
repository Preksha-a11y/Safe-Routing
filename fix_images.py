import re

with open('temp.md', 'r', encoding='utf-8') as f:
    content = f.read()

pattern = re.compile(r'<figure.*?>\s*<img src="(.*?)"\s*/>\s*<figcaption>(.*?)</figcaption>\s*</figure>', re.DOTALL)

def repl(m):
    src = m.group(1)
    caption = m.group(2).replace('\n', ' ').strip()
    return f'![{caption}]({src})'

new_content = pattern.sub(repl, content)

with open('temp2.md', 'w', encoding='utf-8') as f:
    f.write(new_content)
