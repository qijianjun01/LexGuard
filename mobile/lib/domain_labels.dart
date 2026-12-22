const domainLabels = <String, String>{
  'acceptance': '验收',
  'payment': '回款',
  'liability': '违约责任',
  'ip': '知识产权',
  'rent': '租金',
  'deposit': '押金',
  'lease_liability': '租赁违约责任',
  'housing': '房屋交付与维修',
  'privacy': '入户与隐私',
  'lease_term': '租期与退租',
};

String domainLabel(dynamic value) => domainLabels[value] ?? '合同事项';
