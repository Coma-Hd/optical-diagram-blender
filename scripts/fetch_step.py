"""Download Thorlabs' public STEP for one confirmed part number and record its source."""
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlsplit
import argparse, json, re

def query(q,variables):
    request=Request('https://www.thorlabs.com/graphql',data=json.dumps(dict(query=q,variables=variables)).encode(),
                    headers={'Content-Type':'application/json','User-Agent':'Mozilla/5.0'})
    with urlopen(request,timeout=35) as response:
        return json.load(response)['data']

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('item',help='Exact Thorlabs item code, e.g. WPH10M-1064')
    cli.add_argument('folder',type=Path)
    args=cli.parse_args()
    code=args.item.strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,65}',code):
        cli.error('For codes with special characters, use the official product page directly.')
    folder=args.folder
    step=folder/(code+'.step')
    record=folder/(code+'.source.json')
    if step.exists() or record.exists():
        cli.error('A STEP or source record exists. Reuse it or select another folder.')
    slug=query('query($slug:String!){slugInfo(storeId:"Thorlabs-Website",slug:$slug,cultureName:"en"){entityInfo{objectId}}}',{'slug':'item/'+code})['slugInfo']
    if not slug: cli.error('No exact product link. Verify the item on thorlabs.com.')
    product=query('query($id:String!){product(storeId:"Thorlabs-Website",id:$id,currencyCode:"USD",cultureName:"en"){id code assets{name optiUrl}}}',{'id':slug['entityInfo']['objectId']})['product']
    if not product or product['code'].upper()!=code.upper(): cli.error('Item mismatch')
    cad=[a for a in product['assets'] if a['name'].lower().endswith(('.step','.stp'))]
    if len(cad)!=1: cli.error('Expected one STEP file. Review the product CAD list manually.')
    url=cad[0]['optiUrl']
    if not url or not url.startswith('https://media.thorlabs.com/'): cli.error('Check STEP URL manually')
    with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=90) as resp:
        if urlsplit(resp.geturl()).hostname!='media.thorlabs.com': cli.error('Unexpected redirect')
        data=resp.read()
    if b'ISO-10303-21;' not in data[:512] or b'END-ISO-10303-21;' not in data[-1024:]:
        cli.error('Invalid STEP data')
    folder.mkdir(parents=True,exist_ok=True)
    with step.open('xb') as f: f.write(data)
    metadata=dict(item=product['code'],file=step.name,product_url='https://www.thorlabs.com/item/'+code,cad_url=url)
    with record.open('x',encoding='utf-8') as f: json.dump(metadata,f,indent=2)
    print(step, len(data), 'bytes')

if __name__=='__main__':
    main()

