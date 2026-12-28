from collections import OrderedDict
import hashlib,json,threading
import lines

class LineIndex:
    """Retain only decision evidence, never compressed histories, for paged queries."""
    def __init__(self):
        self.guard=threading.Lock()
        self.items=OrderedDict()
        self.max_weight=48000
    @staticmethod
    def fingerprint(generation,scope,request):
        q={k:v for k,v in request.items() if k not in ('page','bucket','status','branch')}
        raw={k:v for k,v in scope.items() if k!='generation'}
        spec=json.dumps([generation,raw,q],sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        return hashlib.sha256(spec.encode('utf-8')).hexdigest()
    def clear(self):
        with self.guard:self.items.clear()
    def run(self,db,generation,raw,s,req,cancel):
        lines.validate(req)
        k=self.fingerprint(generation,raw,req)
        with self.guard:
            entry=self.items.get(k)
            if entry:self.items.move_to_end(k)
        if entry:
            _,head,events=entry
            branch=0 if req.get('branch','target')=='target' else 1
            page=req.get('page',1);start=(page-1)*40;wanted=req.get('status','all')
            bucket=tuple(req['bucket'][g] for g in req['groupBy']) if req.get('bucket') else None
            count=0;rows=[]
            for i,(base,statuses,keys,profit) in enumerate(events):
                if i%512==0 and cancel():raise InterruptedError()
                status=statuses[branch]
                if bucket is not None and bucket not in keys:continue
                if wanted!='all' and status!=wanted:continue
                if start<=count<start+40:
                    rows.append(dict(base,status=status,profit=profit if status=='hit' else None))
                count+=1
            return dict(head,evidence=rows,total=count,page=page,reused=True,fingerprint=k)
        events=[]
        weight=0
        def collect(item,statuses,keys,profit):
            nonlocal weight
            if weight>self.max_weight:return
            weight+=1+len(keys)//3
            if weight>self.max_weight:events.clear();return
            events.append((item,statuses,keys,profit))
        def invalidate():
            nonlocal weight
            weight=self.max_weight+1
            events.clear()
        collect.invalidate=invalidate
        result=lines.run(db,s,req,cancel,collect=collect)
        if cancel():raise InterruptedError()
        if weight<=self.max_weight:
            header={f:v for f,v in result.items() if f not in ('evidence','total','page')}
            with self.guard:
                self.items[k]=(weight,header,events)
                while len(self.items)>10 or sum(entry[0] for entry in self.items.values())>self.max_weight:
                    self.items.popitem(last=False)
        return dict(result,reused=False,fingerprint=k)
