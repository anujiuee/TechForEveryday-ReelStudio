#!/usr/bin/python3
"""Create a new project from an explicit supported recipe; never overwrite."""
import argparse,json,datetime,shutil,sys
from pathlib import Path
root=Path(__file__).resolve().parents[2]
recipes=Path(__file__).parent/'recipes'
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--recipe',required=True,choices=[x.stem for x in recipes.glob('*.json')]);a=p.parse_args()
(root/'reels').mkdir(parents=True,exist_ok=True)
day=datetime.datetime.now().astimezone().date().isoformat()
for i in range(1,1000):
    project=root/'reels'/f'{day}_{a.recipe}-fast-{i:02}'
    try:project.mkdir();break
    except FileExistsError:continue
else:raise SystemExit('No unused project name available')
shutil.copyfile(recipes/(a.recipe+'.json'),project/'brief.json')
sys.path.insert(0,str(root/'reel-tools/publishing'))
from common import opt_in_new_project
opt_in_new_project(project,json.loads((project/'brief.json').read_text()).get('content_type'))
print(json.dumps({'project':str(project),'recipe':a.recipe,'next_stage':'draft'}))
