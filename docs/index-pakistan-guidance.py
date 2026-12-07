from sqlalchemy import select
from types import SimpleNamespace
from app.main import app
from app.models import User
from app.ai.routes import ingest,index_document
from app.ai.schemas import KnowledgeCreate
sources=[
('roads','National Highway Authority','NHA Code annexures: maintenance and improvement standards','https://nha.gov.pk/uploads/topics/16389470316461.pdf#page=40',40,'NHA Code annexures section 5.7 describes maintenance on the National Highway Authority road network. It identifies pothole patching, low and medium severity crack sealing, and upkeep of shoulders and drainage ditches as maintenance activities where required. Applicability is limited to the described NHA network.'),
('waste','Suthra Punjab','Suthra Punjab: reporting waste service issues','https://suthraapi.punjab.gov.pk/index.php',None,'Suthra Punjab describes its channels for reporting waste collection, street sweeping, drainage and sanitation service issues in Punjab. Residents can use the citizen application or the complaint channel to report an issue and share feedback. This is service information and supplies no incident severity thresholds.'),
('lighting','Capital Development Authority','CDA Engineering Wing: streetlight maintenance remit','https://www.cda.gov.pk/engineeringWing',None,'The Capital Development Authority Engineering Wing describes operation and maintenance of street lights and traffic signals among the responsibilities of its electrical and mechanical maintenance directorate. This source covers the CDA service remit in Islamabad and supplies no electrical repair procedure or severity threshold.')]
with app.state.sessions() as db:
 admin=db.scalar(select(User).where(User.role=='admin').order_by(User.created_at).limit(1))
 assert admin
 for category,publisher,title,url,page,text in sources:
  data=KnowledgeCreate(category=category,publisher=publisher,title=title,source_url=url,page=page,text=text,revision='Reviewed source summary 2026-12-07',jurisdiction='Pakistan')
  doc=ingest(data,db,admin)
  index_document(doc.id,SimpleNamespace(app=app),db,admin)
  print(category,doc.index_status)
